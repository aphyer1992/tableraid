NORMAL = 'normal'
HEROIC = 'heroic'


class EncounterBase:
    # Difficulty modes this encounter supports, in display order. Subclasses that
    # have a heroic version list both; a heroic-only fight lists just HEROIC.
    MODES = (NORMAL,)
    # Per-mode tuning numbers: {mode: {key: value}}. Read them through
    # self.tuning[key] so normal and heroic differ only here wherever possible
    # (anything that can't be a number can branch on self.heroic instead).
    TUNING = {}

    def __init__(self, mode=NORMAL):
        self.name = "Base Encounter"
        self.map = None  # Will be set as we join to a map object
        if mode not in self.MODES:
            raise ValueError(f"{type(self).__name__} has no {mode!r} mode (has: {', '.join(self.MODES)})")
        self.mode = mode
        self.tuning = dict(self.TUNING.get(mode, {}))

    @property
    def heroic(self):
        return getattr(self, 'mode', NORMAL) == HEROIC

    def get_boss_display_info(self):
        """
        Returns a list of display items for the boss panel.
        Each item is a dict with 'name' and 'text' keys.
        Default implementation shows only the next card.
        """
        if hasattr(self, 'next_card'):
            return [self.next_card]
        return []
    
    def get_deployment_zone(self):
        assert(False), "EncounterBase.get_deployment_zone() must be overridden in the subclass"

    def setup_map(self, map):
        assert(False), "EncounterBase.setup_map() must be overridden in the subclass"

    def get_map_dimensions(self):
        return(11, 11)  # Default dimensions, can be overridden

    def get_view_window(self):
        """For boards taller than the screen: {'rows': n, 'bottom_row': y} asks the
        frontend to show n rows starting at row y by default (the player can still
        scroll). The frontend re-centres only when bottom_row changes. None (default)
        shows the whole board."""
        return None

    def get_cell_highlights(self):
        """
        Cell overlays for the web frontend, recomputed every time the map is
        serialized (whether or not they actually change turn to turn). This
        is the single hook for anything that colors or decorates map cells.

        Returns a list of highlight dicts, each with a 'kind':
          {'kind': 'ground', 'coords': [Coords, ...], 'color': <css color>}
              Base tile color, e.g. terrain (opaque, replaces the cell background).
          {'kind': 'zone', 'coords': [Coords, ...], 'color': <css color>}
              Translucent overlay, e.g. a hazard's current danger area.
          {'kind': 'icon', 'coords': [Coords, ...], 'image': <name>, 'opacity': <0-1>}
              Preview icon overlay, e.g. a hazard's next-move warning.
        See api/serializers.serialize_map for how these are turned into JSON.

        Default implementation turns self.special_tiles (if the subclass set
        one up) into 'ground' highlights, so subclasses that only need static
        terrain coloring can keep populating that attribute and get 'ground'
        highlights for free; override this (calling super() for the ground
        tiles) to add zones/icons for anything state-dependent.
        """
        return [
            {'kind': 'ground', 'coords': tile_data['coords'], 'color': tile_data['color']}
            for tile_data in getattr(self, 'special_tiles', {}).values()
        ]