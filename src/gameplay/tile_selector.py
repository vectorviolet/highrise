from gameplay.buildings.building import Building, Buildings
from gameplay.tilemap import Tilemap
from gameplay.tiles.tile import Tile


class TileSelector:
    def __init__(self, tilemap: Tilemap | None, mouse, buildings: Buildings) -> None:
        self._tilemap = tilemap
        self.mouse = mouse
        self.buildings = buildings
        self.is_active = False

    @property
    def tilemap(self) -> Tilemap:
        assert self._tilemap is not None, "tilemap not loaded yet"
        return self._tilemap

    @tilemap.setter
    def tilemap(self, tilemap: Tilemap) -> None:
        self._tilemap = tilemap

    def update_selection(self) -> None:
        hovered = self.get_hovered_tile()
        for tile in self.tilemap.tiles():
            tile.selected = tile is hovered
            tile.rect = (
                tile.selected_rect
                if tile.selected and self.is_active
                else tile.unselected_rect
            )

    def get_hovered_tile(self) -> Tile | None:
        for tile in self.tilemap.tiles():
            if tile.is_mouse_over(self.mouse.position):
                return tile
        return None

    def get_selected_tile(self) -> Tile | None:
        for tile in self.tilemap.tiles():
            if tile.selected:
                return tile
        return None

    def get_selected_building(self) -> Building | None:
        tile = self.get_selected_tile()
        if tile is None:
            return None
        for building in self.buildings:
            if building.tile == tile:
                return building
        return None
