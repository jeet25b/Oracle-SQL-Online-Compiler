import unittest
from .object_refresh import metadata_refresh


class MetadataInvalidationTests(unittest.TestCase):
    def plan(self, sql):
        return metadata_refresh([{'statement': sql}])

    def test_ordinary_sql_and_plsql_do_not_reload_objects(self):
        for sql in [
            'SELECT * FROM t', 'INSERT INTO t VALUES (1)', 'UPDATE t SET id=2',
            'DELETE FROM t', 'COMMIT', 'ROLLBACK',
            "BEGIN DBMS_OUTPUT.PUT_LINE('CREATE TABLE demo'); END;",
            'DECLARE CURSOR c IS SELECT id FROM t; BEGIN FOR r IN c LOOP NULL; END LOOP; END;',
            'BEGIN UPDATE t SET id=2; END;',
            "BEGIN NULL; /* EXECUTE IMMEDIATE */ END;",
        ]:
            with self.subTest(sql=sql):
                self.assertEqual(self.plan(sql), {'full': False, 'names': []})

    def test_dynamic_sql_retains_conservative_refresh(self):
        for sql in [
            "BEGIN EXECUTE IMMEDIATE 'CREATE TABLE t (id NUMBER)'; END;",
            "DECLARE n NUMBER; BEGIN n:=DBMS_SQL.OPEN_CURSOR; DBMS_SQL.PARSE(n, 'CREATE TABLE t(id NUMBER)', 1); END;",
        ]:
            self.assertTrue(self.plan(sql)['full'])

    def test_schema_changes_still_refresh(self):
        self.assertEqual(self.plan('CREATE TABLE t(id NUMBER)'), {'full': False, 'names': ['T']})
        self.assertTrue(self.plan('DROP TABLE t')['full'])
        self.assertEqual(self.plan('CREATE OR REPLACE TRIGGER tr BEFORE INSERT ON t BEGIN NULL; END;')['names'], ['TR'])
        self.assertEqual(metadata_refresh([{'statement': 'CREATE TABLE t(id NUMBER)', 'error': 'failed'}]), {'full': False, 'names': []})
