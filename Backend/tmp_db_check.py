import MySQLdb

conn = MySQLdb.connect(host='127.0.0.1', user='root', passwd='', port=3306, db='db')
cur = conn.cursor()
cur.execute('SHOW TABLES')
tables = [row[0] for row in cur.fetchall()]
print('TABLE_COUNT', len(tables))
print('TABLES', tables)
for tbl in tables:
    cur.execute(f'SELECT COUNT(*) FROM `{tbl}`')
    print(tbl, cur.fetchone()[0])
cur.close()
conn.close()
