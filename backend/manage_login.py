"""Local operator command. Run from backend, never accept passwords in argv."""
from getpass import getpass

from api.auth_api import LoginSession, password_hash
from database import SessionLocal, init_db
from models.user import User


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--role", choices=("admin", "operations", "warehouse", "user"))
    args = parser.parse_args()
    username = input("账号 [admin]：").strip() or "admin"
    if len(username) > 50:
        raise SystemExit("账号过长")
    init_db()
    with SessionLocal() as db:
        user = db.query(User).filter_by(username=username).first()
        if user and input("该账号已存在。确认重置密码并退出所有设备？[y/N] ").lower() != "y":
            return
        password = getpass("新密码（至少 12 位）：")
        if not 12 <= len(password) <= 256 or password != getpass("再次输入："):
            raise SystemExit("密码长度不符合要求或两次输入不同，未保存")
        if not user:
            user = User(username=username, role=args.role or ("admin" if username == "admin" else "user"), nickname=username)
            db.add(user)
        else:
            db.query(LoginSession).filter_by(user_id=user.id).delete()
        if args.role:
            if user.role == "admin" and args.role != "admin" and not db.query(User).filter(
                User.role == "admin", User.status == 1, User.id != user.id
            ).first():
                raise SystemExit("请至少保留一个可用管理员")
            user.role = args.role
        user.password = password_hash(password)
        db.commit()
        print("已保存")


if __name__ == "__main__":
    main()
