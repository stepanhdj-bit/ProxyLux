from app.models.enums import OrderStatus, can_transition


def test_valid_transitions():
    assert can_transition(OrderStatus.CREATED, OrderStatus.PENDING_PAYMENT)
    assert can_transition(OrderStatus.PENDING_PAYMENT, OrderStatus.PAID)
    assert can_transition(OrderStatus.PAID, OrderStatus.PROCESSING)
    assert can_transition(OrderStatus.PROCESSING, OrderStatus.PURCHASING)
    assert can_transition(OrderStatus.PURCHASING, OrderStatus.COMPLETED)
    assert can_transition(OrderStatus.PURCHASING, OrderStatus.PROCESSING)  # retry
    assert can_transition(OrderStatus.PURCHASING, OrderStatus.FAILED)
    assert can_transition(OrderStatus.FAILED, OrderStatus.REFUND_PENDING)
    assert can_transition(OrderStatus.REFUND_PENDING, OrderStatus.REFUNDED)
    assert can_transition(OrderStatus.PENDING_PAYMENT, OrderStatus.CANCELLED)


def test_invalid_transitions_rejected():
    # нельзя «перескочить» и нельзя вернуться из терминальных
    assert not can_transition(OrderStatus.CREATED, OrderStatus.COMPLETED)
    assert not can_transition(OrderStatus.PENDING_PAYMENT, OrderStatus.PROCESSING)
    assert not can_transition(OrderStatus.COMPLETED, OrderStatus.PAID)
    assert not can_transition(OrderStatus.REFUNDED, OrderStatus.PAID)
    assert not can_transition(OrderStatus.CANCELLED, OrderStatus.PAID)
    assert not can_transition(OrderStatus.FAILED, OrderStatus.COMPLETED)


def test_all_states_have_transition_table():
    for status in OrderStatus:
        assert status in __import__("app.models.enums", fromlist=["ORDER_TRANSITIONS"]).ORDER_TRANSITIONS
