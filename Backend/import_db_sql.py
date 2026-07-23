import os
import MySQLdb

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SQL_PATH = os.path.normpath(os.path.join(BASE_DIR, '..', 'db.sql'))

print(f'Reading SQL dump from: {SQL_PATH}')
with open(SQL_PATH, 'r', encoding='utf-8', errors='ignore') as f:
    sql = f.read()

# Normalize collations for the MySQL version in use
sql = sql.replace('utf8mb4_0900_ai_ci', 'utf8mb4_unicode_ci')

# Remove simple comments but keep MySQL version-specific /*! ... */ directives
lines = []
for line in sql.splitlines():
    stripped = line.strip()
    if not stripped:
        continue
    if stripped.startswith('--'):
        continue
    if stripped.startswith('/*') and not stripped.startswith('/*!'):
        continue
    lines.append(line)

sql = '\n'.join(lines)

conn = MySQLdb.connect(host='127.0.0.1', user='root', passwd='', port=3306, db='db', charset='utf8mb4')
conn.autocommit(True)
cur = conn.cursor()

cur.execute('SET FOREIGN_KEY_CHECKS=0')
cur.execute('SET UNIQUE_CHECKS=0')
cur.execute('SET SQL_MODE="NO_AUTO_VALUE_ON_ZERO"')

statement = ''
count = 0
for line in sql.splitlines():
    if not line.strip():
        continue
    statement += line + '\n'
    if line.strip().endswith(';'):
        try:
            cur.execute(statement)
            count += 1
        except Exception as e:
            print(f'ERROR executing statement {count+1}: {e}')
            print('--- STATEMENT START ---')
            print(statement)
            print('--- STATEMENT END ---')
            raise
        statement = ''

if statement.strip():
    cur.execute(statement)
    count += 1

cur.execute('SET FOREIGN_KEY_CHECKS=1')
cur.execute('SET UNIQUE_CHECKS=1')
cur.close()
conn.close()
print(f'Imported {count} SQL statements successfully.')
