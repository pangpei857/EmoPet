import unittest
from study_pet.companion_state import CompanionStateMachine


class CompanionStateTests(unittest.TestCase):
    def mood(self,machine,now=1000,**changes):
        args=dict(active=True,kind='focus',paused=False,round_elapsed=200,
                  streak_seconds=0,interval_seconds=3600,confused_level=0,distracted_level=0)
        args.update(changes);return machine.update(now,**args)

    def test_phase_priority(self):
        machine=CompanionStateMachine()
        self.assertEqual(self.mood(machine,active=False).phase,'idle')
        self.assertEqual(self.mood(machine,kind='break',paused=True).phase,'resting')
        self.assertEqual(self.mood(machine,paused=True).phase,'paused')
        self.assertEqual(self.mood(machine,round_elapsed=10,distracted_level=2).phase,'warming')
        self.assertEqual(self.mood(machine,distracted_level=1,confused_level=1).phase,'drifting')
        self.assertEqual(self.mood(machine,confused_level=1).phase,'struggling')
        self.assertEqual(self.mood(machine,streak_seconds=4000).phase,'tired')
        self.assertEqual(self.mood(machine).phase,'focused')

    def test_energy_rhythm_and_cooldown(self):
        machine=CompanionStateMachine()
        self.assertAlmostEqual(self.mood(machine,streak_seconds=2160).energy,.5)
        for n in range(4):machine.note_interaction(1000+n)
        self.assertEqual(self.mood(machine,1004).rhythm,'lively')
        first=self.mood(machine,1005,distracted_level=1)
        self.assertEqual(first.action,'remind')
        self.assertIsNone(self.mood(machine,1006,distracted_level=1).action)
        self.mood(machine,1007)
        self.assertIsNone(self.mood(machine,1008,distracted_level=1).action)
        self.mood(machine,1200)
        self.assertEqual(self.mood(machine,1201,distracted_level=1).action,'remind')
        self.assertEqual(self.mood(machine,1700).rhythm,'quiet')
