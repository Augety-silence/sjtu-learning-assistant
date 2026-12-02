"""迁移旧配置；默认禁止系统弹窗，完成后检查和重试不再访问钥匙串。"""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sjtu_learning_assistant.credential_migration import migrate_credentials


def run(*,check_only=False,allow_one_time_read=False):
    return migrate_credentials(check_only=check_only,allow_one_time_read=allow_one_time_read)


if __name__=='__main__':
    from sjtu_learning_assistant.credential_migration import main
    raise SystemExit(main())
