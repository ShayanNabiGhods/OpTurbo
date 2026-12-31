"""Tests for deterministic genetic optimization behavior."""

import unittest

from opturbo.models import GaSettings, VariableSpec
from opturbo.optimizer import GeneticAlgorithm


class OptimizerTests(unittest.TestCase):
    def test_ga_preserves_bounds_and_improves_baseline(self):
        variables = [VariableSpec("upper.test", "Test", 0.0, -1.0, 1.0, True)]
        settings = GaSettings(population_size=8, generations=5, elite_count=1,
                              mutation_rate=0.5, random_seed=7)
        seen = []

        def evaluate(genome, generation, index):
            value = genome["upper.test"]
            seen.append(value)
            return -(value - 0.65) ** 2, {"cp": -(value - 0.65) ** 2, "ct": 0.0}

        best = GeneticAlgorithm(variables, settings).run(evaluate)
        self.assertTrue(all(-1.0 <= value <= 1.0 for value in seen))
        self.assertGreater(best.fitness, -(0.0 - 0.65) ** 2)

    def test_requires_selected_variable(self):
        with self.assertRaises(ValueError):
            GeneticAlgorithm([VariableSpec("x.y", "Y", 0, -1, 1, False)], GaSettings())

    def test_stops_after_configured_generations_without_significant_improvement(self):
        variables = [VariableSpec("x", "X", 0.0, -1.0, 1.0, True)]
        settings = GaSettings(
            population_size=4, generations=10, elite_count=1,
            convergence_patience=3, convergence_tolerance_percent=0.5,
        )
        optimizer = GeneticAlgorithm(variables, settings)
        evaluations = []

        best = optimizer.run(
            lambda genome, generation, index: (
                evaluations.append((generation, index)) or 0.25, {"cp": 0.25}
            )
        )

        self.assertEqual(best.fitness, 0.25)
        self.assertTrue(optimizer.converged)
        self.assertEqual(optimizer.generations_completed, 4)
        expected_evaluations = settings.population_size + 3 * (optimizer.generations_completed - 1)
        self.assertEqual(len(evaluations), expected_evaluations)

    def test_convergence_settings_are_validated(self):
        variables = [VariableSpec("x", "X", 0.0, -1.0, 1.0, True)]
        with self.assertRaisesRegex(ValueError, "patience"):
            GeneticAlgorithm(variables, GaSettings(convergence_patience=0))
        with self.assertRaisesRegex(ValueError, "tolerance"):
            GeneticAlgorithm(variables, GaSettings(convergence_tolerance_percent=0))

    def test_resume_replays_completed_candidates_and_evaluates_only_the_rest(self):
        variables = [VariableSpec("upper.test", "Test", 0.0, -1.0, 1.0, True)]
        settings = GaSettings(population_size=4, generations=3, elite_count=1,
                              mutation_rate=0.5, random_seed=13)

        def objective(genome, generation, index):
            fitness = -(genome["upper.test"] - 0.25) ** 2
            return fitness, {"cp": fitness, "ct": 0.0}

        original_events = []
        original = GeneticAlgorithm(variables, settings).run(
            objective, on_result=original_events.append)
        saved = {
            (event["generation"], event["candidate"]): event
            for event in original_events[:5]
        }
        resumed_calls = []
        replay_events = []
        resumed = GeneticAlgorithm(variables, settings).run(
            lambda genome, generation, index: (
                resumed_calls.append((generation, index)) or objective(genome, generation, index)
            ),
            on_result=replay_events.append,
            resume_results=saved,
        )

        self.assertEqual(len(resumed_calls), len(original_events) - len(saved))
        self.assertEqual(resumed.fitness, original.fitness)
        self.assertEqual(resumed.genome, original.genome)


if __name__ == "__main__":
    unittest.main()

