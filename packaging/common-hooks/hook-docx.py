"""保留实体模块目录，供 python-docx 从 parts/../templates 读取页眉页脚。"""
from PyInstaller.utils.hooks import collect_data_files

datas = collect_data_files("docx")
module_collection_mode = {"docx": "pyz+py"}
