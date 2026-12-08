"""不足する話し方表の補完DDLと移行カタログを外部接続せず検証。"""
import re
import unittest
from pathlib import Path
from unittest.mock import Mock
from migration_tools import participant_transfer as transfer

ROOT=Path(__file__).resolve().parent.parent

# 正式DDLのテーブル作成部分を取り出す関数
def table_definition(text):
    return re.search(r"CREATE TABLE app.speech_style_profiles \((.*?)\n\);",text,re.S).group(1)

class SpeechStyleRestoreTests(unittest.TestCase):
    # 補完SQLが既存004を一切改変せず再利用することを確認する関数
    def test_matches_formal_definition(self):
        original=(ROOT/"migration_tools/004_speech_style_profiles.sql").read_text(encoding="utf-8")
        restore=(ROOT/"migration_tools/013_restore_speech_style_profiles.sql").read_text(encoding="utf-8")
        self.assertTrue(restore.endswith(original))
        self.assertEqual(table_definition(original),table_definition(restore))

    # 型・主キー・外部キー・制約を確認する関数
    def test_columns_keys_checks(self):
        text=(ROOT/"migration_tools/013_restore_speech_style_profiles.sql").read_text(encoding="utf-8")
        body=table_definition(text)
        self.assertIn("user_id text PRIMARY KEY REFERENCES app.participants(user_id)",body)
        self.assertIn("profile jsonb NOT NULL DEFAULT",body)
        self.assertIn("updated_at timestamptz NOT NULL DEFAULT now()",body)
        self.assertEqual(body.count("CHECK ("),3)
        self.assertIn("jsonb_typeof(profile) = 'object'",body)
        self.assertIn("profile->>'version' = '1'",body)
        for preset in ("neutral","polite","frank","crude","dialect","feminine"):
            self.assertIn("'"+preset+"'",body)
        self.assertNotIn("CREATE INDEX",text)

    # 補完が既存データの更新削除を含まずRLSを維持することを確認する関数
    def test_no_data_mutation_or_silent_skip(self):
        text=(ROOT/"migration_tools/013_restore_speech_style_profiles.sql").read_text(encoding="utf-8")
        statements="\n".join(line for line in text.splitlines() if not line.startswith("--"))
        self.assertNotRegex(statements,r"\b(?:INSERT|UPDATE|DELETE|DROP|TRUNCATE)\b")
        self.assertNotIn("IF NOT EXISTS",statements)
        self.assertIn("ENABLE ROW LEVEL SECURITY",statements)
        self.assertIn("REVOKE ALL ON app.speech_style_profiles FROM PUBLIC, anon, authenticated",statements)
        self.assertTrue(statements.startswith("BEGIN;"))
        self.assertTrue(statements.rstrip().endswith("COMMIT;"))

    # カタログモックに正式3カラムを返す関数
    def connection(self,missing=False):
        conn=Mock();columns=[];primary=[]
        for table in transfer.TABLES:
            if table=="app.speech_style_profiles":
                if not missing:columns.extend([(table,"user_id","text",True,False,False),(table,"profile","jsonb",True,False,False),(table,"updated_at","timestamp with time zone",True,False,False)])
                primary.append((table,"user_id"))
            else:
                columns.append((table,"id","text",True,False,False));primary.append((table,"id"))
        foreign=[] if missing else [("app.speech_style_profiles","app.participants",["user_id"],["user_id"])]
        conn.execute.return_value.fetchall.side_effect=[columns,primary,foreign]
        return conn

    # 欠落表を正確に示し補完後は移行のカタログ照合を通る関数
    def test_missing_then_restored_catalog(self):
        with self.assertRaises(transfer.TransferError) as error:transfer.catalog(self.connection(missing=True))
        self.assertEqual(error.exception.relation,"app.speech_style_profiles")
        self.assertEqual(error.exception.reason,"table_missing_or_invisible")
        source=transfer.catalog(self.connection())
        target=transfer.catalog(self.connection())
        self.assertEqual(source,target)
        self.assertEqual([c[0] for c in target["app.speech_style_profiles"]["columns"]],["user_id","profile","updated_at"])
        self.assertEqual(target["app.speech_style_profiles"]["fks"],[("app.participants",["user_id"],["user_id"])])

if __name__=="__main__":unittest.main()
