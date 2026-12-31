NORMAL = 'normal'
HEROIC = 'heroic'
DUO = 'duo'  # two players, each with their own party (api/duo.py)


class EncounterBase:
    # Difficulty modes this encounter supports, in display order. Subclasses that
    # have a heroic version list both; a heroic-only fight lists just HEROIC.
    MODES = (NORMAL,)
    # Modes for two players, DUO_PARTY_SIZE heroes each. Separate from MODES so that only the
    # two-player lobby offers them. Their numbers go in TUNING too.
    DUO_MODES = ()
    # Per-mode tuning numbers: {mode: {key: value}}. Read them through
    # self.tuning[key] so normal and heroic differ only here wherever possible
    # (anything that can't be a number can branch on self.heroic instead).
    TUNING = {}
    # Most heroes this fight takes (pets like the Voidwalker don't count).
    PARTY_SIZE = 6
    DUO_PARTY_SIZE = 6  # what each player brings, in DUO_MODES
    # A tutorial fight is played from the home screen's Tutorial, and isn't listed under
    # Single Encounter. Leave it out of CAMPAIGN_FIGHTS.
    TUTORIAL = False
    # Trying an idea out: playable from Single Encounter in a group of its own, and marked as
    # unfinished in the encyclopedia. Leave it out of CAMPAIGN_FIGHTS.
    EXPERIMENTAL = False
    # True while perform_boss_turn has stopped halfway for a player's choice. The encounter then
    # calls map.finish_boss_turn() when it has done the rest.
    turn_paused = False
    # Hero classes the setup screen starts with, or None for the first few in the list.
    SUGGESTED_PARTY = None

    def __init__(self, mode=NORMAL):
        self.name = "Base Encounter"
        self.map = None  # Will be set as we join to a map object
        if mode not in self.MODES + self.DUO_MODES:
            raise ValueError(f"{type(self).__name__} has no {mode!r} mode (has: {', '.join(self.MODES + self.DUO_MODES)})")
        self.mode = mode
        self.tuning = dict(self.TUNING.get(mode, {}))

    @property
    def heroic(self):
        return getattr(self, 'mode', NORMAL) == HEROIC

    def on_choice_resolved(self):
        """Called after the player has answered or declined a choice, whoever asked for it."""

    def get_boss_display_info(self):
        """
        Returns a list of display items for the boss panel.
        Each item is a dict with 'name' and 'text' keys.
        Default implementation shows only the next card.
        """
        if hasattr(self, 'next_card'):
            return [{**self.next_card, 'when': 'Next enemy turn'}]
        return []

    def get_card_reference(self):
        """The boss's cards for the encyclopedia: a list of sections, each
        {'title', 'note' (or None), 'cards': [{'name', 'text'}, ...]}. Called on a freshly
        built encounter (no map), once per mode. Override if there is more to it than one
        shuffled deck, e.g. a card with a fixed place, or rules the cards refer to."""
        cards = getattr(self, 'card_list', [])
        return [{'title': 'Deck', 'note': 'Shuffled.', 'cards': cards}] if cards else []

    def get_figure_attack(self, figure):
        """The attack a figure would make right now, for the player to read when they point
        at it: {'physical', 'elemental', 'range', 'note'}, or None if it doesn't attack.
        Override for enemies whose attack isn't just their stats."""
        if not (figure.physical_dmg or figure.elemental_dmg):
            return None
        return {'physical': figure.physical_dmg, 'elemental': figure.elemental_dmg,
                'range': figure.attack_range, 'note': None}

    def get_figure_notes(self, figure):
        """Sentences explaining what a figure does or what is happening to it, shown when the
        player points at it. Its health, defenses, move, attack and conditions are shown
        anyway. Take numbers from self.tuning or the constants the effect itself uses,
        so the text can't go stale."""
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
          {'kind': 'ring', 'coords': [Coords, ...], 'color': <css color>, 'label': <text>, 'dashed': <bool>}
              An outlined area with a light tint. Overlapping rings all stay readable, and squares
              in two or more solid ones show how many. label and dashed are optional.
          {'kind': 'arrow', 'coords': [Coords, ...], 'color': <css color>, 'uncertain': <bool>}
              A path from the first square to the last. uncertain: ends in a '?'.
        Any of them can carry a 'tip': a sentence shown when the player points at one of
        those squares.
        See api/serializers.serialize_map for how these are turned into JSON.

        Default implementation turns self.special_tiles (if the subclass set
        one up) into 'ground' highlights, so subclasses that only need static
        terrain coloring can keep populating that attribute and get 'ground'
        highlights for free; override this (calling super() for the ground
        tiles) to add zones/icons for anything state-dependent.
        """
        return [
            {'kind': 'ground', 'coords': tile_data['coords'], 'color': tile_data['color'],
             **({'tip': tile_data['tip']} if 'tip' in tile_data else {})}
            for tile_data in getattr(self, 'special_tiles', {}).values()
        ]