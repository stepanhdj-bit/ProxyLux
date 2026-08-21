"""FSM-состояния бота."""
from aiogram.fsm.state import State, StatesGroup


class CatalogStates(StatesGroup):
    choosing_country = State()
    choosing_period = State()
    choosing_count = State()
    choosing_protocol = State()


class CheckoutStates(StatesGroup):
    promo = State()


class TopupStates(StatesGroup):
    amount = State()
