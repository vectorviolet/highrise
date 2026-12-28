"""GameSession (gameplay/session.py): the rules on their own, with no Game, panels or
sounds. tests/test_game.py covers the feedback `Game` gives for them."""

import pytest

from app.saves import BuildingRecord, SaveData, Volumes
from gameplay.buildings.boosters import BoosterConfig
from gameplay.buildings.building import AGES, Buildings
from gameplay.session import Built, GameSession, Refusal
from gameplay.tasks import TasksConfig
from gameplay.tilemap import Tilemap

MAX_SIZE = 4


def make_session(*, size=3, money=100_000) -> GameSession:
    buildings = Buildings(boosters=BoosterConfig.load(AGES))
    session = GameSession(
        buildings,
        TasksConfig.load(AGES, 10, MAX_SIZE**2),
        max_size=MAX_SIZE,
        max_building_level=10,
    )
    session.tilemap = Tilemap(size, MAX_SIZE)
    session.player.money = money
    return session


def finish_the_tasks(session: GameSession) -> None:
    session.tasks.restore(set(range(len(session.tasks.tasks))), True)


def board(session: GameSession) -> list[tuple[int, int, int, bool]]:
    return [
        (b.level, b.tile.row_number, b.tile.column_number, b.is_booster)
        for b in session.buildings
    ]


def test_the_tilemap_must_be_loaded_first():
    session = GameSession(
        Buildings(boosters=BoosterConfig.load(AGES)),
        TasksConfig.load(AGES, 10, MAX_SIZE**2),
        max_size=MAX_SIZE,
        max_building_level=10,
    )

    with pytest.raises(AssertionError, match="tilemap not loaded"):
        session.board_is_full()


def test_add_building_is_free_and_keeps_the_draw_order():
    session = make_session(money=0)

    session.add_building(1, 1, 3)
    session.add_building(2, 1, 1)

    assert [b.tile.column_number for b in session.buildings] == [1, 3]
    assert session.player.money == 0


# ── build ────────────────────────────────────────────────────────────────────


def test_build_pays_and_reports_the_building(monkeypatch):
    session = make_session(size=2)
    monkeypatch.setattr("gameplay.session.choice", lambda tiles: (2, 1))

    built = session.build()

    assert isinstance(built, Built)
    assert board(session) == [(1, 2, 1, False)]
    assert built.building is session.buildings[0]
    assert built.cost == session.buildings.get_build_cost()
    assert session.player.money == 100_000 - built.cost


def test_boost_builds_a_booster_at_its_price_once_unlocked():
    session = make_session()
    finish_the_tasks(session)

    built = session.build(booster=True)

    assert isinstance(built, Built)
    assert built.building.is_booster
    assert built.cost == session.buildings.get_booster_cost()
    assert session.player.money == 100_000 - built.cost


@pytest.mark.parametrize(
    ("size", "money", "booster", "refusal"),
    [
        (3, 100_000, True, Refusal.LOCKED),
        (3, 99, False, Refusal.NOT_ENOUGH_MONEY),
        (1, 100_000, False, Refusal.BOARD_FULL),
    ],
)
def test_a_refused_build_changes_nothing(size, money, booster, refusal):
    session = make_session(size=size, money=money)
    if refusal is Refusal.BOARD_FULL:
        session.add_building(1, 1, 1)
    before = board(session)

    assert session.build(booster=booster) is refusal
    assert board(session) == before
    assert session.player.money == money


# ── expand ───────────────────────────────────────────────────────────────────


def test_expand_pays_and_moves_the_buildings_to_the_new_tiles():
    session = make_session(size=3)
    building = session.add_building(1, 2, 2)
    cost = session.tilemap.get_expand_cost()

    assert session.expand() == cost
    assert session.tilemap.row_count == 4
    assert building.tile is session.tilemap[1][1]
    assert session.player.money == 100_000 - cost


@pytest.mark.parametrize(
    ("size", "money", "refusal"),
    [(MAX_SIZE, 100_000, Refusal.MAX_SIZE), (3, 0, Refusal.NOT_ENOUGH_MONEY)],
)
def test_a_refused_expand_changes_nothing(size, money, refusal):
    session = make_session(size=size, money=money)
    tilemap = session.tilemap

    assert session.expand() is refusal
    assert session.tilemap is tilemap and tilemap.row_count == size
    assert session.player.money == money


# ── next age ─────────────────────────────────────────────────────────────────


def test_next_age_pays_and_moves_every_building_to_it():
    session = make_session()
    session.add_building(1, 1, 1)
    finish_the_tasks(session)
    cost = session.tasks.next_age_cost()

    assert session.next_age() == cost
    assert session.buildings.age_number == 1
    assert [b.age_number for b in session.buildings] == [1]
    assert session.player.money == 100_000 - cost


def test_next_age_measures_the_tasks_itself():
    session = make_session()
    for column in range(1, 4):
        session.add_building(3, 1, column)
    session.add_building(3, 2, 1)  # 4 level 3 buildings: 20$ per second

    assert not isinstance(session.next_age(), Refusal)


@pytest.mark.parametrize(
    ("age", "tasks_done", "money", "refusal"),
    [
        (0, False, 100_000, Refusal.TASKS_OPEN),
        (0, True, 0, Refusal.NOT_ENOUGH_MONEY),
        (len(AGES) - 1, False, 100_000, Refusal.MAX_AGE),
    ],
)
def test_a_refused_next_age_changes_nothing(age, tasks_done, money, refusal):
    session = make_session(money=money)
    session.buildings.age_number = age
    if tasks_done:
        finish_the_tasks(session)

    assert session.next_age() is refusal
    assert session.buildings.age_number == age
    assert session.player.money == money


# ── sell and payouts ─────────────────────────────────────────────────────────


def test_sell_pays_only_for_a_building_on_the_board():
    session = make_session(money=0)
    building = session.add_building(2, 1, 1)

    assert session.sell(building) is True
    assert session.sell(building) is False
    assert not session.buildings
    assert session.player.money == building.sell_price


def test_pay_out_applies_the_boosters_and_returns_what_was_paid():
    session = make_session(money=0)
    session.add_building(5, 1, 1, "left", booster=True)  # covers (1, 2)
    building = session.add_building(1, 1, 2, "left")
    multiplier = session.buildings.income_multiplier(building)
    assert multiplier > 1

    paid = session.pay_out(building, 100)

    assert paid == int(100 * multiplier)
    assert session.player.money == paid


# ── saves ────────────────────────────────────────────────────────────────────


def test_an_applied_save_is_captured_again():
    data = SaveData(
        1,
        3,
        750,
        (
            BuildingRecord(2, 1, 1, "right", False, 0.25),
            BuildingRecord(1, 2, 2, "left", True, 0.0),
        ),
        frozenset({0}),
        True,
        Volumes(0.1, 0.2),
    )
    session = make_session(money=0)

    session.apply_save(data)
    captured = session.capture_save(Volumes(0.3, 0.4))

    assert captured == data  # volumes aren't compared
    assert captured.volumes == Volumes(0.3, 0.4)


def test_an_applied_save_holds_its_values_to_what_a_building_can_have():
    session = make_session()
    data = SaveData(
        0,
        2,
        0,
        (BuildingRecord(99, 1, 1, None, False, 5.0),),
        frozenset(),
        False,
        Volumes(0.5, 0.5),
    )

    session.apply_save(data)

    (building,) = session.buildings
    assert (building.level, building.income_fraction) == (10, 0.0)
    assert building.door_side is not None


def test_an_age_beyond_the_last_is_ignored():
    session = make_session()

    session.buildings.set_age(session.buildings.max_age_number + 1)

    assert session.buildings.age_number == 0
