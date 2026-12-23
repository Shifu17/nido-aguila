"""Recargos por pago tardío: del 1 al 5 cuota normal; del 6 al 15, $50; del 16 a fin de mes, otros $50."""
from datetime import date

import pytest

from nido_aguila.servicios import ajustes, avisos, cobros
from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios import jugadores as j
from nido_aguila.servicios.errores import ErrorPermiso, ErrorUsuario


class Reloj:
    """La fecha de hoy para cargos, jugadores y cobros (los recibos se fechan con ella)."""

    def __init__(self, monkeypatch) -> None:
        self.dia = date(2027, 1, 1)
        for modulo in (cg, j):
            monkeypatch.setattr(modulo, "hoy", lambda: self.dia)
        monkeypatch.setattr(cg, "ahora", lambda: f"{self.dia.isoformat()} 09:00:00")
        monkeypatch.setattr(cobros, "ahora", lambda: f"{self.dia.isoformat()} 12:00:00")

    def ir(self, d: int, mes: int = 1) -> None:
        self.dia = date(2027, mes, d)


@pytest.fixture
def reloj(monkeypatch) -> Reloj:
    return Reloj(monkeypatch)


@pytest.fixture
def club(con, admin, reloj) -> dict[str, int]:
    """Regla de fábrica (vence el 5, $50 el 6 y $50 el 16) desde enero de 2027; tres familias."""
    con.execute("UPDATE ajustes SET valor='5' WHERE clave='dia_vencimiento'")
    ajustes.guardar_recargos(con, admin, ajustes.Recargos(True, 6, 5000, 16, 5000, "2027-01"))
    ana = j.guardar_tutor(con, admin, j.Tutor(None, "Ana López", "8441234567"))
    jose = j.guardar_tutor(con, admin, j.Tutor(None, "José Peña", "8180001234"))
    marta = j.guardar_tutor(con, admin, j.Tutor(None, "Marta Cruz", "8445550101"))
    alta = date(2026, 6, 1)
    ids = {
        "ana": ana, "jose": jose, "marta": marta,
        "luis": j.inscribir_jugador(con, admin, ana, "Luis López", date(2015, 3, 4), fecha_alta=alta),
        "mateo": j.inscribir_jugador(con, admin, jose, "Mateo Peña", date(2014, 1, 2), fecha_alta=alta),
        "emi": j.inscribir_jugador(con, admin, marta, "Emiliano Cruz", date(2013, 7, 9), fecha_alta=alta),
    }
    cg.generar(con, admin, "mensualidad", "2027-01")
    return ids


def mensualidad(con, jugador_id: int, periodo: str = "2027-01") -> cg.Cargo:
    return next(c for c in cg.cargos_de_jugador(con, jugador_id, incluir_cancelados=True)
                if c.tipo == "mensualidad" and c.periodo == periodo)


def recargos_de(con, jugador_id: int, incluir_cancelados: bool = False) -> list[cg.Cargo]:
    return [c for c in cg.cargos_de_jugador(con, jugador_id, incluir_cancelados) if c.recargo]


def pagar(con, sesion, tutor_id: int, cargo: cg.Cargo, monto: int | None = None) -> int:
    return cobros.cobrar(con, sesion, tutor_id, {cargo.id: monto or cargo.saldo}, "efectivo")


def test_del_1_al_5_no_hay_recargo(con, admin, club, reloj):
    reloj.ir(5)
    assert cg.aplicar_recargos(con, admin) == 0
    assert not recargos_de(con, club["luis"])


def test_del_6_al_15_cincuenta_pesos(con, admin, club, reloj):
    pagar(con, admin, club["ana"], mensualidad(con, club["luis"]))      # Luis pagó a tiempo
    reloj.ir(6)
    assert cg.aplicar_recargos(con, admin) == 2
    assert not recargos_de(con, club["luis"])
    r = recargos_de(con, club["mateo"])
    assert [(c.importe, c.saldo, c.vence) for c in r] == [(5000, 5000, "2027-01-06")]
    assert "Mensualidad enero 2027" in r[0].descripcion and r[0].concepto == "Recargo por pago tardío"
    reloj.ir(15)
    assert cg.aplicar_recargos(con, admin) == 0          # el mismo recargo no se repite


def test_del_16_a_fin_de_mes_otros_cincuenta(con, admin, club, reloj):
    reloj.ir(10)
    cg.aplicar_recargos(con, admin)
    pagar(con, admin, club["jose"], mensualidad(con, club["mateo"]))   # Mateo pagó el día 10: solo el primero
    reloj.ir(16)
    assert cg.aplicar_recargos(con, admin) == 2        # Luis y Emiliano, segundo recargo
    assert [c.importe for c in recargos_de(con, club["mateo"])] == [5000]
    assert [c.importe for c in recargos_de(con, club["luis"])] == [5000, 5000]
    reloj.ir(10, mes=2)                                  # en febrero ya no crece el de enero
    cg.aplicar_recargos(con, admin)
    assert len(recargos_de(con, club["luis"])) == 2
    assert cg.total_saldo(cobros.adeudos_de_tutor(con, club["ana"])) == 60000 + 10000


def test_cuenta_la_fecha_del_recibo_aunque_el_programa_no_se_abriera(con, admin, club, reloj):
    """Pagó el día 10 y el programa revisó recargos hasta el 20: solo le toca el primero."""
    reloj.ir(10)
    pagar(con, admin, club["jose"], mensualidad(con, club["mateo"]))
    reloj.ir(20)
    cg.aplicar_recargos(con, admin)
    assert [c.importe for c in recargos_de(con, club["mateo"])] == [5000]
    assert len(recargos_de(con, club["luis"])) == 2


def test_un_abono_no_quita_el_recargo(con, admin, club, reloj):
    pagar(con, admin, club["ana"], mensualidad(con, club["luis"]), 20000)
    reloj.ir(6)
    cg.aplicar_recargos(con, admin)
    assert len(recargos_de(con, club["luis"])) == 1


def test_recibo_cancelado_no_cuenta_como_pagado(con, admin, club, reloj):
    pago = pagar(con, admin, club["ana"], mensualidad(con, club["luis"]))
    cobros.cancelar_recibo(con, admin, pago, "Se cobró a otra familia")
    reloj.ir(6)
    cg.aplicar_recargos(con, admin)
    assert len(recargos_de(con, club["luis"])) == 1


def test_recargo_perdonado_no_se_vuelve_a_poner(con, admin, club, reloj):
    reloj.ir(6)
    cg.aplicar_recargos(con, admin)
    r = recargos_de(con, club["luis"])[0]
    cg.cancelar_cargo(con, admin, r.id, "Pagó el día 5 por transferencia")
    reloj.ir(7)
    cg.aplicar_recargos(con, admin)
    assert not recargos_de(con, club["luis"])
    assert len(recargos_de(con, club["luis"], incluir_cancelados=True)) == 1


def test_cancelar_la_mensualidad_cancela_sus_recargos(con, admin, club, reloj):
    reloj.ir(16)
    cg.aplicar_recargos(con, admin)
    cg.cancelar_cargo(con, admin, mensualidad(con, club["emi"]).id, "Se dio de baja el día 1")
    assert cg.adeudo_de_jugador(con, club["emi"]) == []
    cancelados = recargos_de(con, club["emi"], incluir_cancelados=True)
    assert len(cancelados) == 2 and all(c.cancelado for c in cancelados)
    assert all("Se canceló la mensualidad" in (c.motivo_cancelacion or "") for c in cancelados)


def test_no_se_cobra_tarde_lo_que_se_genero_tarde(con, admin, club, reloj):
    """Si el club genera las mensualidades el día 8, el primer recargo no aplica; el del 16 sí."""
    reloj.ir(8, mes=2)
    cg.generar(con, admin, "mensualidad", "2027-02")
    cg.aplicar_recargos(con, admin)
    feb = [c for c in recargos_de(con, club["luis"]) if "febrero" in c.descripcion]
    assert feb == []
    reloj.ir(16, mes=2)
    cg.aplicar_recargos(con, admin)
    feb = [c for c in recargos_de(con, club["luis"]) if "febrero" in c.descripcion]
    assert [c.vence for c in feb] == ["2027-02-16"]


def test_solo_desde_el_mes_configurado(con, admin, club, reloj):
    reloj.ir(6)
    ajustes.guardar_recargos(con, admin, ajustes.Recargos(True, 6, 5000, 16, 5000, "2027-02"))
    assert cg.aplicar_recargos(con, admin) == 0


def test_beca_completa_no_paga_recargo(con, admin, reloj):
    con.execute("UPDATE ajustes SET valor='5' WHERE clave='dia_vencimiento'")
    ajustes.guardar_recargos(con, admin, ajustes.Recargos(True, 6, 5000, 16, 5000, "2027-01"))
    ana = j.guardar_tutor(con, admin, j.Tutor(None, "Ana López", "8441234567"))
    luis = j.inscribir_jugador(con, admin, ana, "Luis López", date(2015, 3, 4), fecha_alta=date(2026, 6, 1))
    cg.asignar_beca(con, admin, luis, 10000, "Talento", "2027-01")
    cg.generar(con, admin, "mensualidad", "2027-01")
    reloj.ir(20)
    assert cg.aplicar_recargos(con, admin) == 0


def test_apagados_no_ponen_nada(con, admin, club, reloj):
    ajustes.guardar_recargos(con, admin, ajustes.Recargos(False, 6, 5000, 16, 5000, "2027-01"))
    reloj.ir(20)
    assert cg.aplicar_recargos(con, admin) == 0


def test_solo_el_segundo(con, admin, club, reloj):
    ajustes.guardar_recargos(con, admin, ajustes.Recargos(True, 6, 0, 16, 10000, "2027-01"))
    reloj.ir(20)
    cg.aplicar_recargos(con, admin)
    assert [c.importe for c in recargos_de(con, club["luis"])] == [10000]


def test_el_recargo_se_cobra_como_cualquier_cargo(con, admin, club, reloj):
    reloj.ir(6)
    cg.aplicar_recargos(con, admin)
    adeudos = cobros.adeudos_de_tutor(con, club["ana"])
    assert [c.recargo for c in adeudos] == [False, True]      # primero la mensualidad, luego su recargo
    pago = cobros.cobrar(con, admin, club["ana"], {c.id: c.saldo for c in adeudos}, "efectivo")
    assert cobros.obtener_recibo(con, pago).total == 60000 + 5000
    assert cobros.adeudos_de_tutor(con, club["ana"]) == []


def test_el_aviso_de_adeudo_incluye_el_recargo(con, admin, club, reloj):
    reloj.ir(7)
    cg.aplicar_recargos(con, admin)
    a = avisos.aviso_de(con, "adeudo", club["ana"], al=reloj.dia)
    assert a is not None and a.total == 65000
    assert "Recargo por pagar después del día 5" in avisos.detalle(a)
    assert "Del 6 al 15: $50.00 de recargo" in avisos.valores(con, a)["recargos"]


def test_ajustes_de_recargos_validan(con, admin, cajero):
    con.execute("UPDATE ajustes SET valor='5' WHERE clave='dia_vencimiento'")
    with pytest.raises(ErrorPermiso):
        ajustes.guardar_recargos(con, cajero, ajustes.Recargos(True, 6, 5000, 16, 5000, "2027-01"))
    for malo in (ajustes.Recargos(True, 5, 5000, 16, 5000, "2027-01"),      # antes del vencimiento
                 ajustes.Recargos(True, 6, 5000, 6, 5000, "2027-01"),       # el segundo antes del primero
                 ajustes.Recargos(True, 6, 5000, 29, 5000, "2027-01"),
                 ajustes.Recargos(True, 6, -1, 16, 5000, "2027-01"),
                 ajustes.Recargos(True, 6, 5000, 16, 5000, "2027-13")):
        with pytest.raises(ErrorUsuario):
            ajustes.guardar_recargos(con, admin, malo)
    ajustes.guardar_recargos(con, admin, ajustes.Recargos(True, 6, 5000, 16, 5000, "2027-01"))
    with pytest.raises(ErrorUsuario, match="primer recargo"):
        ajustes.guardar_general(con, admin, "Club", 10, 3)           # vencer el 10 chocaría con el recargo del 6
    assert ajustes.texto_recargos(ajustes.leer_recargos(con), 5) == (
        "Del 1 al 5: cuota normal. Del 6 al 15: $50.00 de recargo. Del 16 a fin de mes: otros $50.00.")


def test_el_concepto_de_recargo_no_sale_en_ajustes(con):
    assert "Recargo por pago tardío" not in [c.nombre for c in ajustes.listar_conceptos(con)]


def test_los_recargos_no_se_borran(con, admin, club, reloj):
    import sqlite3
    reloj.ir(6)
    cg.aplicar_recargos(con, admin)
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("DELETE FROM recargos")
