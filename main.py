import os
import pydicom
import csv
import json
import re
from tqdm import tqdm
from pathlib import Path

# --- Configuration ---
INPUT_DIR = './input_dicom'
OUTPUT_DIR = './output_deid'
MAPPING_FILE = 'patient_mapping.csv'
PROGRESS_FILE = 'processed_files.json'

class DicomDeidWorker:
    def __init__(self):
        self.mapping = {}
        self.processed_files = set()
        self.last_seq = 0
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        self.load_metadata()

    def load_metadata(self):
        if os.path.exists(MAPPING_FILE):
            with open(MAPPING_FILE, 'r', encoding='utf-8-sig') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    self.mapping[row['환자번호']] = {
                        "seq": row['시퀀스번호'],
                        "real_name": row['실제환자명'],
                        "pseudo_name": row['가명화된환자명']
                    }
                    self.last_seq = max(self.last_seq, int(row['시퀀스번호']))

        if os.path.exists(PROGRESS_FILE):
            with open(PROGRESS_FILE, 'r') as f:
                try:
                    self.processed_files = set(json.load(f))
                except json.JSONDecodeError:
                    self.processed_files = set()

    def save_metadata(self):
        with open(MAPPING_FILE, 'w', encoding='utf-8-sig', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(['시퀀스번호', '환자번호', '실제환자명', '가명화된환자명'])
            for pid, data in self.mapping.items():
                writer.writerow([data['seq'], pid, data['real_name'], data['pseudo_name']])

        with open(PROGRESS_FILE, 'w') as f:
            json.dump(list(self.processed_files), f)

    def mask_name(self, name):
        name_str = str(name).strip()
        if not name_str: return "Anonymous"
        return f"{name_str[0]}XX"

    def clean_text(self, text):
        return re.sub(r'[\/:*?"<>|]', '', str(text)).replace(' ', '_')

    def get_info(self, pid, real_name):
        if pid not in self.mapping:
            self.last_seq += 1
            seq = f"{self.last_seq:06d}"
            self.mapping[pid] = {
                "seq": seq,
                "real_name": real_name,
                "pseudo_name": f"P_{seq}"
            }
        return self.mapping[pid]

    def run(self):
        all_files = [str(f) for f in Path(INPUT_DIR).rglob('*') if f.is_file() and not f.name.startswith('.')]
        to_do = [f for f in all_files if f not in self.processed_files]

        print(f"[*] Total: {len(all_files)} | Remaining: {len(to_do)}")

        for f_path in tqdm(to_do, desc="Processing DICOM"):
            try:
                ds = pydicom.dcmread(f_path)
                pid = ds.get("PatientID", "NoID")
                pname = ds.get("PatientName", "NoName")

                info = self.get_info(pid, pname)

                # De-id tags
                ds.PatientID = info['seq']
                ds.PatientName = info['pseudo_name'] # 요청하신 대로 가명화된 이름 적용

                # Filename components
                acc = self.clean_text(ds.get("AccessionNumber", "NoAcc"))
                desc = self.clean_text(ds.get("StudyDescription", "NoDesc"))
                date = ds.get("StudyDate", "00000000")

                new_name = f"{info['seq']}_{acc}_{desc}_{date}.dcm"
                save_dir = os.path.join(OUTPUT_DIR, info['seq'])
                os.makedirs(save_dir, exist_ok=True)

                ds.save_as(os.path.join(save_dir, new_name))
                self.processed_files.add(f_path)

                if len(self.processed_files) % 50 == 0:
                    self.save_metadata()
            except Exception as e:
                continue

        self.save_metadata()

if __name__ == "__main__":
    DicomDeidWorker().run()
