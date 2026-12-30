"""A compact, reproducible real-valued genetic algorithm."""

from __future__ import annotations

from dataclasses import dataclass
from contextlib import closing
import math
import random
from typing import Callable, Iterator, Mapping

from .models import GaSettings, VariableSpec
from .objectives import OBJECTIVES


Genome = dict[str, float]
Evaluator = Callable[[Genome, int, int], tuple[float, dict]]
GenerationEvaluator = Callable[[list[tuple[int, Genome]], int], Iterator[tuple[int, float, dict]]]
ResumeResults = Mapping[tuple[int, int], dict]


@dataclass
class Individual:
    """One candidate design and its evaluated fitness."""

    genome: Genome
    fitness: float | None = None
    result: dict | None = None


class GeneticAlgorithm:
    """Maximize an expensive objective using elitism and tournament selection."""

    def __init__(self, variables: list[VariableSpec], settings: GaSettings):
        self.variables = [variable for variable in variables if variable.optimize]
        self.settings = settings
        self.random = random.Random(settings.random_seed)
        self.converged = False
        self.generations_completed = 0
        if settings.objective not in OBJECTIVES:
            raise ValueError(f"Unknown optimization objective: {settings.objective}")
        if not self.variables:
            raise ValueError("Select at least one design variable for optimization.")
        if settings.population_size < 2:
            raise ValueError("Population size must be at least 2.")
        if not 0 <= settings.elite_count < settings.population_size:
            raise ValueError("Elite count must be smaller than the population.")
        if settings.generations < 1 or settings.tournament_size < 1:
            raise ValueError("Generations and tournament size must be positive.")
        if settings.convergence_patience < 1:
            raise ValueError("Convergence patience must be at least one generation.")
        if (not math.isfinite(settings.convergence_tolerance_percent)
                or not 0 < settings.convergence_tolerance_percent <= 100):
            raise ValueError("Relative fitness tolerance must be greater than 0 and no more than 100 percent.")
        if not 0 <= settings.crossover_rate <= 1 or not 0 <= settings.mutation_rate <= 1:
            raise ValueError("Crossover and mutation probabilities must be between 0 and 1.")
        if not math.isfinite(settings.mutation_scale) or settings.mutation_scale < 0:
            raise ValueError("Mutation scale must be finite and nonnegative.")
        for variable in self.variables:
            if (not all(math.isfinite(v) for v in (variable.value, variable.minimum, variable.maximum))
                    or variable.minimum >= variable.maximum
                    or not variable.minimum <= variable.value <= variable.maximum):
                raise ValueError(f"Invalid value or bounds for {variable.label}.")

    def _random_genome(self) -> Genome:
        return {item.key: self.random.uniform(item.minimum, item.maximum) for item in self.variables}

    def _baseline_genome(self) -> Genome:
        return {item.key: item.value for item in self.variables}

    def _tournament(self, population: list[Individual]) -> Individual:
        size = min(self.settings.tournament_size, len(population))
        choices = self.random.sample(population, size)
        return max(choices, key=lambda item: item.fitness if item.fitness is not None else float("-inf"))

    def _child(self, first: Individual, second: Individual) -> Individual:
        genome: Genome = {}
        for variable in self.variables:
            a, b = first.genome[variable.key], second.genome[variable.key]
            if self.random.random() < self.settings.crossover_rate:
                weight = self.random.random()
                value = weight * a + (1.0 - weight) * b
            else:
                value = a if self.random.random() < 0.5 else b
            if self.random.random() < self.settings.mutation_rate:
                span = variable.maximum - variable.minimum
                value += self.random.gauss(0.0, self.settings.mutation_scale * span)
            genome[variable.key] = variable.clamp(value)
        return Individual(genome)

    def run(
        self,
        evaluate: Evaluator,
        on_result: Callable[[dict], None] | None = None,
        should_stop: Callable[[], bool] | None = None,
        evaluate_generation: GenerationEvaluator | None = None,
        resume_results: ResumeResults | None = None,
    ) -> Individual:
        """Run all generations and return the best evaluated individual."""
        self.converged = False
        self.generations_completed = 0
        population = [Individual(self._baseline_genome())]
        population.extend(Individual(self._random_genome()) for _ in range(self.settings.population_size - 1))
        best: Individual | None = None
        evaluation_number = 0
        stagnant_generations = 0
        for generation in range(1, self.settings.generations + 1):
            previous_best = best.fitness if best is not None else None
            pending = [(index, item.genome.copy()) for index, item in enumerate(population, 1)
                       if item.fitness is None]

            def cached_result(index: int, genome: Genome) -> tuple[float, dict] | None:
                if resume_results is None:
                    return None
                saved = resume_results.get((generation, index))
                if saved is None:
                    return None
                saved_genome = saved.get("genome")
                if saved_genome != genome:
                    raise ValueError(
                        f"Saved candidate {generation}/{index} does not match the regenerated GA genome."
                    )
                fitness = float(saved.get("fitness", saved.get("cp", float("nan"))))
                if not math.isfinite(fitness):
                    raise ValueError(f"Saved candidate {generation}/{index} has non-finite fitness.")
                return fitness, saved

            if evaluate_generation:
                replayed: dict[int, tuple[float, dict]] = {}
                live: list[tuple[int, Genome]] = []
                for index, genome in pending:
                    cached = cached_result(index, genome)
                    if cached is None:
                        live.append((index, genome))
                    else:
                        replayed[index] = cached
                live_results = iter(evaluate_generation(live, generation))

                def ordered_generation_results():
                    for index, _genome in pending:
                        if index in replayed:
                            yield index, *replayed[index]
                        else:
                            yield next(live_results)

                results = ordered_generation_results()
            else:
                def sequential_results():
                    for index, genome in pending:
                        cached = cached_result(index, genome)
                        if cached is None:
                            yield index, *evaluate(genome, generation, index)
                        else:
                            yield index, *cached

                results = sequential_results()
            # Closing a generation waits for its active stages, even on Stop or error.
            with closing(results):
                for expected_index, _ in pending:
                    if should_stop and should_stop():
                        if best is None:
                            raise RuntimeError("Optimization stopped before any candidate finished.")
                        return best
                    try:
                        index, fitness, result = next(results)
                    except StopIteration:
                        if should_stop and should_stop() and best is not None:
                            return best
                        raise RuntimeError("Generation ended before all candidates were evaluated.")
                    if index != expected_index:
                        raise RuntimeError("Candidate result order does not match its generation.")
                    if not math.isfinite(fitness):
                        raise ValueError("Candidate fitness must be finite.")
                    individual = population[index - 1]
                    evaluation_number += 1
                    individual.fitness, individual.result = fitness, result
                    event = {
                        **result, "evaluation": evaluation_number, "generation": generation,
                        "candidate": index, "fitness": fitness, "genome": individual.genome.copy(),
                    }
                    if on_result:
                        on_result(event)
                    if best is None or fitness > (best.fitness if best.fitness is not None else float("-inf")):
                        best = Individual(individual.genome.copy(), fitness, result.copy())
            self.generations_completed = generation
            if previous_best is not None and best is not None:
                improvement = best.fitness - previous_best
                scale = max(abs(previous_best), abs(best.fitness), 1e-12)
                required_improvement = (
                    self.settings.convergence_tolerance_percent / 100.0 * scale
                )
                if improvement < required_improvement:
                    stagnant_generations += 1
                else:
                    stagnant_generations = 0
                if stagnant_generations >= self.settings.convergence_patience:
                    self.converged = True
                    break
            if generation == self.settings.generations:
                break
            population.sort(key=lambda item: item.fitness if item.fitness is not None else float("-inf"), reverse=True)
            elites = [Individual(item.genome.copy(), item.fitness, item.result) for item in population[: self.settings.elite_count]]
            children = elites
            while len(children) < self.settings.population_size:
                children.append(self._child(self._tournament(population), self._tournament(population)))
            population = children
        if best is None:
            raise RuntimeError("The optimizer produced no result.")
        return best
