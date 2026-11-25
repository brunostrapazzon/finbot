import sqlite3
from datetime import date

from finbot.backup import fazer_backup
from finbot.db.session import criar_engine, init_db, sessionmaker_para
from finbot.seed import popular


def _db(tmp_path):
    caminho = tmp_path / "finbot.db"
    eng = criar_engine(f"sqlite:///{caminho.as_posix()}")
    init_db(eng)
    with sessionmaker_para(eng)() as s:
        popular(s, date(2026, 11, 25))
    eng.dispose()
    return caminho


def _contar(caminho):
    with sqlite3.connect(caminho) as c:
        return c.execute("select count(*) from transacoes").fetchone()[0]


def test_backup_e_sqlite_valido_com_os_mesmos_dados(tmp_path):
    db = _db(tmp_path)
    destino = fazer_backup(db, tmp_path / "bk", manter=3, hoje=date(2026, 11, 25))
    assert destino.name == "finbot-2026-11-25.db"
    assert _contar(destino) == _contar(db) > 0


def test_mantem_so_os_mais_novos(tmp_path):
    db = _db(tmp_path)
    for dia in range(1, 6):
        fazer_backup(db, tmp_path / "bk", manter=3, hoje=date(2026, 11, dia))
    nomes = sorted(p.name for p in (tmp_path / "bk").iterdir())
    assert nomes == ["finbot-2026-11-03.db", "finbot-2026-11-04.db", "finbot-2026-11-05.db"]


def test_dois_backups_no_mesmo_dia_viram_um(tmp_path):
    db = _db(tmp_path)
    fazer_backup(db, tmp_path / "bk", manter=3, hoje=date(2026, 11, 1))
    fazer_backup(db, tmp_path / "bk", manter=3, hoje=date(2026, 11, 1))
    assert len(list((tmp_path / "bk").iterdir())) == 1


def test_nao_apaga_arquivos_que_nao_sao_backup(tmp_path):
    db = _db(tmp_path)
    (tmp_path / "bk").mkdir()
    (tmp_path / "bk" / "anotacao.txt").write_text("x")
    for dia in range(1, 6):
        fazer_backup(db, tmp_path / "bk", manter=1, hoje=date(2026, 11, dia))
    assert (tmp_path / "bk" / "anotacao.txt").exists()
