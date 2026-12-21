import hashlib
from types import SimpleNamespace
import pytest
from src.application.service import Workspace, AppError
from tests.test_application import request, poll, server


def test_pdf_reader_bounds_and_deleted_source(tmp_path):
    import pymupdf
    ws = Workspace(tmp_path)
    pdf = pymupdf.open()
    for text in ('FIRST PAGE', 'SECOND PAGE'):
        pdf.new_page().insert_text((40, 40), text)
    raw = pdf.tobytes()
    digest = hashlib.sha256(raw).hexdigest()
    (tmp_path / (digest + '.pdf')).write_bytes(raw)
    with ws.connect() as conn:
        conn.execute('INSERT INTO documents VALUES (?,?,?,?,?)', (digest, 'fixture.pdf', 2, '[]', b''))
    first = ws.page_image(digest, 1)
    assert first.startswith(b'\x89PNG') and first != ws.page_image(digest, 2)
    for number in (0, 3):
        with pytest.raises(AppError):
            ws.page_image(digest, number)
    ws.delete(digest)
    with pytest.raises(AppError):
        ws.page_image(digest, 1)


def test_project_preferences_reach_model_and_validation(server, monkeypatch):
    from src.application import general
    seen = []
    def chat(ws, question, model, turns, *args):
        seen.append(turns[0]['content'])
        return {'answer': 'Test', 'task_type': 'general'}
    monkeypatch.setattr(general, 'chat', chat)
    body = dict(question='Tell me about trees', task='general', model='test', instructions='Use Java examples.')
    status, result = request(server, '/api/tasks', body)
    assert status == 202
    assert poll(server, result['job_id'])['status'] == 'done'
    assert 'Use Java examples.' in seen[-1]
    for instructions in ([], 'a' * 1201):
        assert request(server, '/api/tasks', dict(body, instructions=instructions))[0] == 400
    for path in ('/api/page/xyz/1', '/api/page/'+'a'*64+'/0/extra', '/api/page/'+'a'*64+'/NaN'):
        assert request(server, path)[0] == 400
