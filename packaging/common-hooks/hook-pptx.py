"""PPT 备注等部件通过实体模块目录定位配套模板。"""
from PyInstaller.utils.hooks import collect_data_files

datas = collect_data_files("pptx")
module_collection_mode = {"pptx": "pyz+py"}
