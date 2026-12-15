import unittest
from app.world import initialize_world, advance_world, world_summary, resolve_faction_choice

class WorldSimulationTests(unittest.TestCase):
    def setUp(self):
        self.state = {"rooms": {"a": {"name":"Hall", "npc":{"name":"Mira", "role":"guide"}}, "b": {"name":"Vault"}}, "log": []}
        initialize_world(self.state)

    def test_world_clock_and_summary(self):
        advance_world(self.state, 4)
        data = world_summary(self.state)
        self.assertEqual(data["turn"], 4)
        self.assertIn(data["phase"], ("Dawn", "Day", "Dusk", "Night"))
        self.assertEqual(set(data["factions"]), {"wardens", "cult", "scavengers"})
        self.assertTrue(data["events"])

    def test_faction_choice_changes_standing_and_influence(self):
        before = self.state["world"]["factions"]["wardens"]["influence"]
        self.assertTrue(resolve_faction_choice(self.state, "wardens", "support"))
        self.assertEqual(self.state["faction_standing"]["wardens"], 10)
        self.assertGreater(self.state["world"]["factions"]["wardens"]["influence"], before)
        self.assertFalse(resolve_faction_choice(self.state, "unknown", "support"))

    def test_npc_locations_are_tracked(self):
        self.assertEqual(self.state["world"]["npc_locations"]["Mira"], "a")

if __name__ == "__main__": unittest.main()
