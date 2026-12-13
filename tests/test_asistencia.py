"""Reglas de citas.dominio.asistencia: Python puro, sin BD."""

from citas.dominio.asistencia import DESCUENTO, MAX_NO_SHOWS, Historial, bloqueado, descuento


def test_bloqueado_a_partir_de_n_no_shows():
    assert not bloqueado(Historial(0, 0, MAX_NO_SHOWS - 1))
    assert bloqueado(Historial(0, 0, MAX_NO_SHOWS))


def test_descuento_cada_10_con_ticket():
    assert descuento(Historial(9, 0, 0)) == 0
    assert descuento(Historial(10, 0, 0)) == DESCUENTO  # la 11.ª lleva descuento
    assert descuento(Historial(10, 1, 0)) == 0  # ya lo ha usado (o lo tiene en una reserva futura)
    assert descuento(Historial(19, 1, 0)) == 0
    assert descuento(Historial(20, 1, 0)) == DESCUENTO  # la 21.ª
    assert descuento(Historial(20, 2, 0)) == 0
