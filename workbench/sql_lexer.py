"""Oracle quote/comment-aware lexical boundaries for server execution and binds."""
import re


def tokens(source):
    i = 0
    while i < len(source):
        start, ch = i, source[i]
        if ch.isspace():
            i += 1
            continue
        kind = "symbol"
        if source.startswith("--", i):
            end = source.find("\n", i)
            i = len(source) if end < 0 else end
            kind = "comment"
        elif source.startswith("/*", i):
            end = source.find("*/", i + 2)
            i = len(source) if end < 0 else end + 2
            kind = "comment"
        elif ch.lower() == "q" and source[i:i+2].lower() == "q'" and i + 2 < len(source):
            opening = source[i+2]
            closing = {"[": "]", "(": ")", "{": "}", "<": ">"}.get(opening, opening)
            end = source.find(closing + "'", i + 3)
            i = len(source) if end < 0 else end + 2
            kind = "literal"
        elif ch in "\"'":
            kind = "literal" if ch == "'" else "identifier"
            i += 1
            while i < len(source):
                if source[i] == ch:
                    if i + 1 < len(source) and source[i+1] == ch:
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
        else:
            match = re.match(r"[A-Za-z_][A-Za-z0-9_$#]*|[0-9]+", source[i:])
            if match:
                i += len(match[0])
                kind = "word"
            else:
                i += 1
        yield {"kind": kind, "text": source[start:i], "start": start, "end": i}


def split_statements(source, sqlplus=False, client_command=None, *, infer_block_end=False, slash_terminated=None, statement_starts=None):
    result, words = [], []
    start, skip_until = 0, 0
    plsql = False
    block_depth = 0
    previous_word = ""

    def emit(end):
        nonlocal start, words, plsql, block_depth, previous_word
        part = source[start:end].strip()
        if any(t["kind"] != "comment" for t in tokens(part)):
            result.append(part)
        start, words, plsql = end, [], False
        block_depth, previous_word = 0, ""

    for token in tokens(source):
        if token["start"] < skip_until or token["kind"] == "comment":
            continue
        line_start = source.rfind("\n", 0, token["start"]) + 1
        line_end = source.find("\n", token["end"])
        if line_end < 0:
            line_end = len(source)
        line = source[line_start:line_end].strip()
        # Uploaded lab files may contain plain headings before actual SQL. End
        # that prose buffer BEFORE detecting a stored-program header; otherwise
        # its words hide CREATE TRIGGER and internal semicolons split the body.
        if (statement_starts and not plsql and token["kind"] == "word"
                and token["text"].upper() in statement_starts
                and not source[line_start:token["start"]].strip()):
            prefix = source[start:line_start]
            significant = [item for item in tokens(prefix) if item["kind"] != "comment"]
            if significant:
                first = significant[0]["text"].upper()
                first_line = prefix[significant[0]["start"]:].splitlines()[0].strip()
                recognized = first in statement_starts or (client_command and client_command.match(first_line))
                if not recognized:
                    emit(line_start)
        is_client_command = (
            not plsql and sqlplus and client_command and client_command.match(line)
            and not source[line_start:token["start"]].strip()
        )
        if is_client_command:
            # SQL*Plus commands can only start a new buffer. In particular, a
            # multiline UPDATE's SET clause must remain part of its SQL statement.
            prefix_has_sql = any(item["kind"] != "comment" for item in tokens(source[start:line_start]))
        else:
            prefix_has_sql = True
        if is_client_command and not prefix_has_sql:
            if source[start:line_start].strip():
                emit(line_start)
            result.append(line)
            skip_until = line_end
            start, words = line_end, []
            continue
        if token["kind"] == "word" and len(words) < 8:
            words.append(token["text"].upper())
        plsql = bool(re.match(r"^(?:BEGIN|DECLARE)\b|^CREATE (?:OR REPLACE )?(?:(?:NON)?EDITIONABLE )?(?:PROCEDURE|FUNCTION|PACKAGE|TRIGGER|TYPE)\b", " ".join(words)))
        if infer_block_end and plsql and re.match(
            r"^(?:BEGIN|DECLARE)\b|^CREATE (?:OR REPLACE )?(?:(?:NON)?EDITIONABLE )?TRIGGER\b",
            " ".join(words),
        ):
            word = token["text"].upper() if token["kind"] == "word" else ""
            if word == "BEGIN" or (word == "CASE" and previous_word != "END"):
                block_depth += 1
            if previous_word == "END" and block_depth and (word == "CASE" or token["text"] == ";"):
                block_depth -= 1
                if block_depth == 0 and token["text"] == ";":
                    # A fresh SQL statement is unambiguous here. Leave explicit slash handling below.
                    following = next((item for item in tokens(source[token["end"]:])
                                      if item["kind"] != "comment"), None)
                    if following and following["text"].upper() in {
                        "CREATE", "ALTER", "DROP", "DECLARE", "SELECT", "WITH", "INSERT",
                        "UPDATE", "DELETE", "MERGE", "COMMIT", "ROLLBACK", "TRUNCATE",
                    }:
                        emit(token["end"])
                        continue
            previous_word = word
        if token["kind"] == "symbol" and token["text"] == "/" and line == "/":
            if source[start:token["start"]].strip():
                count = len(result)
                emit(token["start"])
                if slash_terminated is not None and len(result) > count:
                    slash_terminated.add(count)
            start, words, plsql = token["end"], [], False
        elif token["kind"] == "symbol" and token["text"] == ";" and not plsql:
            emit(token["end"])
    if start < len(source):
        emit(len(source))
    return result


def bind_names(source):
    return set(ordered_bind_names(source))


def trigger_correlation_names(source):
    """Trigger row correlation records are supplied by Oracle, not the client."""
    parts = [token for token in tokens(source) if token['kind'] != 'comment']
    header = ' '.join(token['text'].upper() for token in parts[:7])
    if not re.match(r'^CREATE (?:OR REPLACE )?(?:(?:NON)?EDITIONABLE )?TRIGGER\b', header):
        return set()
    names = {'NEW', 'OLD', 'PARENT'}
    for index, token in enumerate(parts):
        if token['kind'] != 'word' or token['text'].upper() != 'REFERENCING':
            continue
        cursor = index + 1
        while cursor < len(parts) and parts[cursor]['text'].upper() in {'NEW', 'OLD', 'PARENT'}:
            cursor += 1
            if cursor < len(parts) and parts[cursor]['text'].upper() == 'AS':
                cursor += 1
            if cursor >= len(parts) or parts[cursor]['kind'] not in {'word', 'identifier'}:
                break
            names.add(parts[cursor]['text'].strip('"').upper())
            cursor += 1
        break
    return names


def ordered_bind_names(source):
    """Return bind names in their first textual occurrence order."""
    parts = list(tokens(source))
    names, seen = [], set()
    correlations = trigger_correlation_names(source)
    for index, (token, following) in enumerate(zip(parts, parts[1:])):
        name = following["text"].upper()
        if (token["kind"] == "symbol" and token["text"] == ":"
            and following["kind"] == "word" and following["start"] == token["end"]
            and (index == 0 or parts[index-1]["text"] != ":") and name not in seen and name not in correlations):
            names.append(name); seen.add(name)
    return names


def out_bind_names(source):
    """Return bind names used as assignment targets or RETURNING INTO outputs."""
    parts = list(tokens(source))
    names = set()
    for index, (colon, name) in enumerate(zip(parts, parts[1:])):
        if colon["kind"] != "symbol" or colon["text"] != ":" or name["kind"] != "word":
            continue
        after = parts[index + 2:index + 4]
        if len(after) == 2 and after[0]["text"] == ":" and after[1]["text"] == "=":
            names.add(name["text"].upper())
    for index, token in enumerate(parts):
        if token["kind"] != "word" or token["text"].upper() != "RETURNING":
            continue
        for candidate in parts[index + 1:]:
            if candidate["kind"] == "word" and candidate["text"].upper() == "INTO":
                into_index = parts.index(candidate, index + 1)
                if into_index + 2 < len(parts) and parts[into_index + 1]["text"] == ":" and parts[into_index + 2]["kind"] == "word":
                    names.add(parts[into_index + 2]["text"].upper())
                break
            if candidate["kind"] == "symbol" and candidate["text"] == ";":
                break
    return names


def normalize_execution_whitespace(source):
    """Normalize code separators without changing literal, comment, or line layout."""
    def clean_code(text):
        # A document vertical tab is a line boundary, never a deleted separator.
        text = text.replace('\v', '\n\t')
        text = re.sub(r'[\u2028\u2029]', '\n', text)
        return re.sub(
            r'[\u0000-\u0008\u000c\u000e-\u001f\u007f-\u009f'
            r'\u00a0\u00ad\u034f\u061c\u1680\u2000-\u200f'
            r'\u202a-\u202f\u205f\u2060-\u206f\u3000\ufeff]',
            ' ', text,
        )

    # Lexical tokens protect ordinary/q-quoted strings, quoted identifiers,
    # and comments before any character replacement takes place.
    pieces, end = [], 0
    for token in tokens(source):
        pieces.append(clean_code(source[end:token['start']]))
        protected = token['kind'] in {'literal', 'identifier', 'comment'}
        pieces.append(token['text'] if protected else clean_code(token['text']))
        end = token['end']
    pieces.append(clean_code(source[end:]))
    cleaned = ''.join(pieces)

    # Retain the existing uploaded-name repair, but never join across lines.
    result, previous, end = [], None, 0
    for token in tokens(cleaned):
        gap = cleaned[end:token['start']]
        suffix = (gap and re.fullmatch(r'[ \t]+', gap)
                  and previous and previous['kind'] == 'word'
                  and re.fullmatch(r'[A-Za-z][A-Za-z0-9_$#]*', previous['text'])
                  and previous['text'].upper() not in {
                      'SELECT', 'FROM', 'JOIN', 'INTO', 'UPDATE', 'TABLE', 'WHERE',
                      'SET', 'AS', 'AND', 'OR', 'BY', 'ORDER', 'GROUP', 'HAVING',
                      'ON', 'VALUES', 'RETURNING', 'BEGIN', 'END', 'DECLARE',
                      'CREATE', 'ALTER', 'DROP', 'DELETE', 'INSERT', 'MERGE',
                  }
                  and token['kind'] == 'word' and token['text'].startswith('_'))
        if not suffix:
            result.append(gap)
        result.append(token['text'])
        previous, end = token, token['end']
    result.append(cleaned[end:])
    return ''.join(result)


def is_plsql_statement(source):
    words = [token["text"].upper() for token in tokens(source) if token["kind"] == "word"][:8]
    return bool(re.match(
        r"^(?:BEGIN|DECLARE)\b|^CREATE (?:OR REPLACE )?(?:(?:NON)?EDITIONABLE )?(?:PROCEDURE|FUNCTION|PACKAGE|TRIGGER|TYPE)\b",
        " ".join(words),
    ))


def prepare_statement(source):
    source = normalize_execution_whitespace(source)
    return source if is_plsql_statement(source) else re.sub(r";\s*$", "", source.strip())
