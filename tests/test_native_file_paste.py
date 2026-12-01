from types import SimpleNamespace
from sjtu_learning_assistant.native_file_paste import pasteboard_files


def url(value):
    return SimpleNamespace(filePathURL=lambda:SimpleNamespace(absoluteString=lambda:value))


def test_finder_file_urls_are_decoded_deduplicated_and_directories_are_not_attachments(tmp_path):
    file=tmp_path/'中文 文件.txt';file.write_text('clipboard fixture')
    board=SimpleNamespace(readObjectsForClasses_options_=lambda classes, options:[url(file.as_uri()),url(file.as_uri()),url(tmp_path.as_uri()),url('https://example.com/x'),url('file://remote/tmp/file')])
    assert pasteboard_files(board,object(),'fileURLs')==(str(file),)


def test_plain_filename_and_missing_file_are_not_promoted_to_paths(tmp_path):
    assert pasteboard_files(SimpleNamespace(readObjectsForClasses_options_=lambda *_:[]),object(),'fileURLs')==()
    assert pasteboard_files(SimpleNamespace(readObjectsForClasses_options_=lambda *_:[url((tmp_path/'absent.txt').as_uri())]),object(),'fileURLs')==()
