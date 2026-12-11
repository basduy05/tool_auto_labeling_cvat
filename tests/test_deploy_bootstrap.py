"""Unsupported/incomplete environments must fail before asking for judge credentials."""
import pytest
from deployment import start


def setup(monkeypatch,tmp_path):
    monkeypatch.setattr(start,'ROOT',tmp_path)
    monkeypatch.setattr(start.sys,'argv',['start.py'])
    def unexpected(*a,**kw):raise AssertionError('Do not request credentials before runtime checks')
    monkeypatch.setattr(start.getpass,'getpass',unexpected)


def test_new_host_python_gets_actionable_error_before_password(monkeypatch,tmp_path,capsys):
    setup(monkeypatch,tmp_path)
    monkeypatch.setattr(start.sys,'version_info',(3,14,0))
    with pytest.raises(SystemExit) as error:start.main()
    assert error.value.code==2
    assert '.venv312/bin/python' in capsys.readouterr().err
    assert not (tmp_path/'data').exists()


def test_missing_uvicorn_is_reported_before_password(monkeypatch,tmp_path,capsys):
    setup(monkeypatch,tmp_path)
    monkeypatch.setattr(start.sys,'version_info',(3,12,0))
    monkeypatch.setattr(start.importlib.util,'find_spec',lambda name:None if name=='uvicorn' else object())
    with pytest.raises(SystemExit) as error:start.main()
    assert error.value.code==2
    assert 'Missing dependencies: uvicorn' in capsys.readouterr().err
    assert not (tmp_path/'data').exists()
