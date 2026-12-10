"""Locate confirmed ORA-02291 literal INSERT values without rerunning DML."""
import re
from .sql_lexer import tokens


def quote_identifier(value):
    return '"' + value.replace('"', '""') + '"'


def sql_string(value):
    return "'" + value.replace("'", "''") + "'"


def identifier(token):
    if token['kind'] == 'identifier':
        return token['text'][1:-1].replace('""', '"')
    if token['kind'] == 'word' and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_$#]*', token['text']):
        return token['text'].upper()
    raise ValueError('Unsupported identifier')


def group(parts, index):
    if parts[index]['text'] != '(':
        raise ValueError('Expected parentheses')
    depth, groups, start = 1, [], index + 1
    for i in range(start, len(parts)):
        text = parts[i]['text']
        if text == '(':
            depth += 1
        elif text == ')':
            depth -= 1
            if depth == 0:
                return groups + [parts[start:i]], i + 1
        elif text == ',' and depth == 1:
            groups.append(parts[start:i])
            start = i + 1
    raise ValueError('Unclosed parentheses')


def insert_rows(source):
    parts = [t for t in tokens(source) if t['kind'] != 'comment']
    if not parts or parts[0]['text'].upper() != 'INSERT':
        return []
    # Conditional branches and INSERT SELECT cannot be evaluated from literals.
    if any(t['kind'] == 'word' and t['text'].upper() in {'WHEN', 'FIRST'} for t in parts):
        return []
    rows, i = [], 1
    while i < len(parts):
        if parts[i]['text'].upper() != 'INTO':
            i += 1
            continue
        i += 1
        table, owner = identifier(parts[i]), None
        i += 1
        if parts[i]['text'] == '.':
            owner, table = table, identifier(parts[i + 1])
            i += 2
        columns, i = group(parts, i)
        columns = [identifier(column[0]) if len(column) == 1 else None for column in columns]
        if parts[i]['text'].upper() != 'VALUES':
            return []
        i += 1
        while True:
            values, i = group(parts, i)
            if len(columns) != len(values):
                return []
            rows.append((owner, table, dict(zip(columns, values))))
            if len(rows) > 200:
                return []
            if i + 1 < len(parts) and parts[i]['text'] == ',' and parts[i + 1]['text'] == '(':
                i += 1
            else:
                break
    return rows


def literal(parts):
    text = ''.join(t['text'] for t in parts)
    if '\n' in text or '\r' in text or len(text) > 4000:
        return None
    # Never execute user expressions, calls, subqueries, or bind variables.
    if re.fullmatch(r"'(?:[^']|'')*'", text) or re.fullmatch(r'[+-]?\d+(?:\.\d+)?', text):
        return text
    if text.upper() == 'NULL':
        return 'NULL'
    return None


def missing_parent_diagnostic(source, error, query):
    """query returns JSON-array rows from read-only SQL in the failing session.

    Ambiguous/unsupported SQL or unavailable metadata retains Oracle's error.
    """
    match = re.search(r'ORA-02291:.*?\(([^()]+)\)', error, re.S | re.I)
    if not match:
        return error
    try:
        owner, constraint = match[1].rsplit('.', 1)
        owner, constraint = owner.strip('"'), constraint.strip('"')
        rows = insert_rows(source)
        if not rows:
            return error
        metadata = query(
            'SELECT JSON_ARRAY(c.table_name, cc.column_name, p.owner, p.table_name, pc.column_name) AS payload '
            'FROM all_constraints c JOIN all_cons_columns cc '
            'ON cc.owner=c.owner AND cc.constraint_name=c.constraint_name '
            'JOIN all_constraints p ON p.owner=c.r_owner AND p.constraint_name=c.r_constraint_name '
            'JOIN all_cons_columns pc ON pc.owner=p.owner AND pc.constraint_name=p.constraint_name AND pc.position=cc.position '
            f"WHERE c.owner={sql_string(owner)} AND c.constraint_name={sql_string(constraint)} AND c.constraint_type='R' ORDER BY cc.position"
        )
        if not metadata or any(len(row) != 5 for row in metadata):
            return error
        table, parent_owner, parent_table = metadata[0][0], metadata[0][2], metadata[0][3]
        for row_owner, row_table, values in rows:
            if row_table != table or (row_owner and row_owner != owner):
                continue
            key_parts = [values.get(m[1], []) for m in metadata]
            key = [literal(parts) for parts in key_parts]
            if any(value in (None, 'NULL', "''") for value in key):
                continue
            # Self-referencing parent rows supplied in the same atomic INSERT
            # are not evidence of a missing parent in the session's tables.
            if any(pt == parent_table and (po or owner) == parent_owner and
                   [literal(pv.get(m[4], [])) for m in metadata] == key
                   for po, pt, pv in rows):
                continue
            where = ' AND '.join(f'{quote_identifier(m[4])}={value}' for m, value in zip(metadata, key))
            found = query(f'SELECT JSON_ARRAY(COUNT(*)) AS payload FROM {quote_identifier(parent_owner)}.{quote_identifier(parent_table)} WHERE {where} AND ROWNUM=1')
            if found != [[0]]:
                continue
            start = key_parts[0][0]['start']
            line_start = source.rfind('\n', 0, start) + 1
            line_end = source.find('\n', start)
            if line_end < 0:
                line_end = len(source)
            line = source[line_start:line_end].expandtabs(8)
            column = len(source[line_start:start].expandtabs(8))
            line_number = source.count('\n', 0, start) + 1
            columns = ', '.join(m[1] for m in metadata)
            return (f'Missing parent key: {table}.{columns} = {", ".join(key)} '
                    f'has no matching row in {parent_owner}.{parent_table} (line {line_number}).\n'
                    + line + '\n' + ' ' * column + '*\n\nOracle diagnostic:\n' + error)
    except Exception:
        # Diagnosis must never replace the real execution error with a new one.
        return error
    return error