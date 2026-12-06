"""Stage 1 hierarchical empirical-Bayes baseline (BASE1-BASE8).

Count features use a Gamma-Poisson conjugate prior; quantity and duration features use a
normal-normal model on ``log1p``. Children shrink to their parent level with
method-of-moments ``tau^2``, and the robust score is
``r = log1p(q) - mu_log`` with ``z = r / sigma_floor``. The variance floor uses the MAD
factor once (``1.4826``), a delta-method term and an epsilon; scores are finite.

The artifact stores only integers and decimal strings. It is content-addressed and never
mutated: promotion is a registry pointer change.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Any

from immune.domain.detection import (
    CONTEXT_ORDER,
    FEATURE_KINDS,
    BaselineConfig,
    FeatureKind,
    FeatureVector,
    ModelContext,
    canonical_hash,
)
from immune.domain.detection import (
    ArtifactManifest as DetectionArtifactManifest,
)

BASELINE_FEATURES: tuple[str, ...] = (
    "event_count",
    "qty_in",
    "qty_out",
    "allocation_qty",
    "max_gap_minutes",
    "overdue_obligations",
    "pick_without_allocation_qty",
    "temp_breaches",
    "duplicate_serial",
)

_SCALE = Decimal("0.000001")
_SELECTION_VERSION = "baseline.select.v1"


def _q(value: Decimal) -> Decimal:
    return value.quantize(_SCALE)


def _d(value: Decimal) -> str:
    return f"{_q(value):.6f}"


def _log1p(value: Decimal) -> Decimal:
    if value <= Decimal("-1"):
        return Decimal("0")
    return Decimal(str(math.log1p(float(value))))


def _expm1(value: Decimal) -> Decimal:
    try:
        return Decimal(str(math.expm1(float(value))))
    except (OverflowError, ValueError):
        return Decimal("0")


def _variance(values: Sequence[Decimal]) -> Decimal:
    if len(values) < 2:
        return Decimal("0")
    mean = sum(values, Decimal("0")) / Decimal(len(values))
    return sum(((value - mean) ** 2 for value in values), Decimal("0")) / Decimal(len(values) - 1)


def _median(values: Sequence[Decimal]) -> Decimal:
    if not values:
        return Decimal("0")
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / Decimal("2")


def _mad(values: Sequence[Decimal]) -> Decimal:
    if not values:
        return Decimal("0")
    centre = _median(values)
    return _median([abs(value - centre) for value in values])


def context_keys(vector: FeatureVector) -> dict[ModelContext, str]:
    return {
        ModelContext.SKU_LOCATION: f"{vector.gtin}|{vector.location_key}",
        ModelContext.SKU: vector.gtin,
        ModelContext.FAMILY_ZONE: f"{vector.sku_family}|{vector.zone_key}",
        ModelContext.FAMILY: vector.sku_family,
        ModelContext.ZONE: vector.zone_key,
        ModelContext.GLOBAL: "*",
    }


def _is_count_feature(name: str) -> bool:
    kind = FEATURE_KINDS.get(name)
    if kind is None:
        return name.startswith("count.")
    return kind is FeatureKind.COUNT


def _value_as_decimal(vector: FeatureVector, name: str) -> Decimal:
    return Decimal(str(vector.features.get(name, 0)))


@dataclass(frozen=True, slots=True)
class BaselineParameter:
    level: ModelContext
    context: str
    feature: str
    model: str
    n: int
    mean: Decimal
    variance: Decimal
    log_mean: Decimal
    prior_mean: Decimal
    prior_variance: Decimal
    shrinkage: Decimal
    effective_sample: Decimal
    baseline_mean: Decimal
    baseline_log: Decimal

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "level": self.level.value,
            "context": self.context,
            "feature": self.feature,
            "model": self.model,
            "n": self.n,
            "mean": _d(self.mean),
            "variance": _d(self.variance),
            "log_mean": _d(self.log_mean),
            "prior_mean": _d(self.prior_mean),
            "prior_variance": _d(self.prior_variance),
            "shrinkage": _d(self.shrinkage),
            "effective_sample": _d(self.effective_sample),
            "baseline_mean": _d(self.baseline_mean),
            "baseline_log": _d(self.baseline_log),
        }

    @classmethod
    def from_canonical_dict(cls, raw: Mapping[str, Any]) -> BaselineParameter:
        return cls(
            level=ModelContext(str(raw["level"])),
            context=str(raw["context"]),
            feature=str(raw["feature"]),
            model=str(raw["model"]),
            n=int(raw["n"]),
            mean=Decimal(str(raw["mean"])),
            variance=Decimal(str(raw["variance"])),
            log_mean=Decimal(str(raw["log_mean"])),
            prior_mean=Decimal(str(raw["prior_mean"])),
            prior_variance=Decimal(str(raw["prior_variance"])),
            shrinkage=Decimal(str(raw["shrinkage"])),
            effective_sample=Decimal(str(raw["effective_sample"])),
            baseline_mean=Decimal(str(raw["baseline_mean"])),
            baseline_log=Decimal(str(raw["baseline_log"])),
        )


@dataclass(frozen=True, slots=True)
class VarianceFloor:
    feature: str
    mad: Decimal
    robust_scale: Decimal
    delta_method: Decimal
    epsilon: Decimal
    sigma_floor: Decimal

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "feature": self.feature,
            "mad": _d(self.mad),
            "robust_scale": _d(self.robust_scale),
            "delta_method": _d(self.delta_method),
            "epsilon": _d(self.epsilon),
            "sigma_floor": _d(self.sigma_floor),
        }

    @classmethod
    def from_canonical_dict(cls, raw: Mapping[str, Any]) -> VarianceFloor:
        return cls(
            feature=str(raw["feature"]),
            mad=Decimal(str(raw["mad"])),
            robust_scale=Decimal(str(raw["robust_scale"])),
            delta_method=Decimal(str(raw["delta_method"])),
            epsilon=Decimal(str(raw["epsilon"])),
            sigma_floor=Decimal(str(raw["sigma_floor"])),
        )


@dataclass(frozen=True, slots=True)
class BaselineScore:
    feature: str
    level: ModelContext
    shrinkage: Decimal
    effective_sample: Decimal
    baseline_value: Decimal
    variance_floor: Decimal
    observed: Decimal
    residual: Decimal
    z: Decimal

    def canonical_components(self) -> dict[str, Decimal]:
        return {
            "observed": self.observed,
            "expected": self.baseline_value,
            "log_residual": self.residual,
            "sigma_floor": self.variance_floor,
            "shrinkage": self.shrinkage,
            "effective_sample": self.effective_sample,
            "z": self.z,
        }


@dataclass(frozen=True, slots=True)
class BaselineArtifact:
    manifest: DetectionArtifactManifest
    parameters: Mapping[str, Mapping[str, BaselineParameter]]
    floors: Mapping[str, VarianceFloor]
    minimum_support: int = 5
    feature_schema_hash: str = ""
    model_health: Mapping[str, Any] = field(default_factory=dict)

    @property
    def artifact_id(self) -> str:
        return canonical_hash(
            {
                "manifest": self.manifest.canonical_dict(include_created_at=False),
                "baseline": self.canonical_params(),
            }
        )

    @property
    def registry_manifest(self) -> DetectionArtifactManifest:
        """The registry row for the fitted baseline, keyed by the full artifact hash."""
        return replace(self.manifest, content_hash=self.artifact_id)

    def parameter(self, vector: FeatureVector, feature: str) -> BaselineParameter | None:
        keys = context_keys(vector)
        for level in (
            ModelContext.SKU_LOCATION,
            ModelContext.SKU,
            ModelContext.FAMILY_ZONE,
            ModelContext.FAMILY,
            ModelContext.ZONE,
            ModelContext.GLOBAL,
        ):
            params = self.parameters.get(level.value, {})
            parameter = params.get(f"{keys[level]}|{feature}")
            if parameter is not None:
                return parameter
        return None

    def score(self, vector: FeatureVector, feature: str) -> BaselineScore | None:
        parameter = self.parameter(vector, feature)
        floor = self.floors.get(feature)
        if parameter is None or floor is None:
            return None
        observed = _value_as_decimal(vector, feature)
        value = _log1p(observed)
        residual = value - parameter.baseline_log
        z = residual / floor.sigma_floor if floor.sigma_floor > 0 else Decimal("0")
        return BaselineScore(
            feature=feature,
            level=parameter.level,
            shrinkage=parameter.shrinkage,
            effective_sample=parameter.effective_sample,
            baseline_value=parameter.baseline_mean,
            variance_floor=floor.sigma_floor,
            observed=observed,
            residual=residual,
            z=z,
        )

    def score_vector(self, vector: FeatureVector) -> tuple[BaselineScore, ...]:
        rows = [
            result
            for name in self.parameters.get("_features", {})
            if (result := self.score(vector, name)) is not None
        ]
        rows.sort(key=lambda row: row.feature)
        return tuple(rows)

    def canonical_params(self) -> dict[str, Any]:
        return {
            "contexts": {
                level: {
                    key: parameter.canonical_dict() for key, parameter in sorted(params.items())
                }
                for level, params in sorted(self.parameters.items())
                if level != "_features"
            },
            "features": sorted(self.parameters.get("_features", {})),
            "floors": {
                feature: floor.canonical_dict() for feature, floor in sorted(self.floors.items())
            },
            "feature_schema_hash": self.feature_schema_hash,
            "minimum_support": self.minimum_support,
            "model_health": dict(self.model_health),
        }

    def to_bytes(self) -> bytes:
        import rfc8785

        return rfc8785.dumps(
            {
                "manifest": self.manifest.canonical_dict(include_created_at=False),
                "baseline": self.canonical_params(),
            }
        )

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> BaselineArtifact:
        manifest_raw = raw["manifest"]
        manifest = DetectionArtifactManifest(
            family=str(manifest_raw["family"]),
            version=str(manifest_raw["version"]),
            scope=str(manifest_raw["scope"]),
            params=dict(manifest_raw.get("params", {})),
            preprocessing=tuple(manifest_raw.get("preprocessing", ())),
            calibration=dict(manifest_raw.get("calibration", {})),
            feature_schema_version=str(manifest_raw["feature_schema_version"]),
            training_manifest_hash=str(manifest_raw["training_manifest_hash"]),
            training_split=str(manifest_raw["training_split"]),
            code_version=str(manifest_raw["code_version"]),
            dependency_lock_hash=str(manifest_raw["dependency_lock_hash"]),
        )
        expected = raw.get("artifact_id")
        if expected is not None:
            recomputed = canonical_hash(
                {
                    "manifest": manifest.canonical_dict(include_created_at=False),
                    "baseline": raw["baseline"],
                }
            )
            if str(expected) != recomputed:
                raise ValueError("baseline artifact hash mismatch")
        body = raw["baseline"]
        parameters: dict[str, dict[str, BaselineParameter]] = defaultdict(dict)
        for level, rows in body.get("contexts", {}).items():
            for key, value in rows.items():
                parameters[str(level)][key] = BaselineParameter.from_canonical_dict(value)
        parameters["_features"] = {
            str(name): BaselineParameter(
                level=ModelContext.GLOBAL,
                context="*",
                feature=str(name),
                model="marker",
                n=0,
                mean=Decimal("0"),
                variance=Decimal("0"),
                log_mean=Decimal("0"),
                prior_mean=Decimal("0"),
                prior_variance=Decimal("0"),
                shrinkage=Decimal("0"),
                effective_sample=Decimal("0"),
                baseline_mean=Decimal("0"),
                baseline_log=Decimal("0"),
            )
            for name in body.get("features", [])
        }
        floors = {
            str(feature): VarianceFloor.from_canonical_dict(value)
            for feature, value in body.get("floors", {}).items()
        }
        return cls(
            manifest=manifest,
            parameters={str(level): dict(rows) for level, rows in parameters.items()},
            floors=floors,
            minimum_support=int(body.get("minimum_support", 5)),
            feature_schema_hash=str(body.get("feature_schema_hash", "")),
            model_health=dict(body.get("model_health", {})),
        )


def _fit_parameter(
    *,
    level: ModelContext,
    context: str,
    feature: str,
    values: Sequence[Decimal],
    parent: BaselineParameter | None,
    config: BaselineConfig,
) -> BaselineParameter:
    n = len(values)
    model = "gamma_poisson" if _is_count_feature(feature) else "normal_normal"
    mean = sum(values, Decimal("0")) / Decimal(n) if n else Decimal("0")
    variance = _variance(values)
    if model == "gamma_poisson":
        log_mean = _log1p(mean)
        parent_mean = parent.baseline_mean if parent is not None else mean
        parent_variance = parent.variance if parent is not None else max(variance, mean)
        tau2 = max(parent_variance - parent_mean, config.variance_floor_epsilon)
        prior_strength = parent_mean / tau2 if parent_mean > 0 else Decimal("0")
        if n < config.minimum_support or parent is None:
            shrinkage = Decimal("1") if parent is not None else Decimal("0")
            effective = prior_strength if parent is not None else Decimal(n)
            baseline_mean = parent_mean if parent is not None else mean
        else:
            shrinkage = prior_strength / (prior_strength + Decimal(n))
            effective = Decimal(n) + prior_strength
            baseline_mean = shrinkage * parent_mean + (Decimal("1") - shrinkage) * mean
        baseline_log = _log1p(baseline_mean)
        stored_variance = variance
    else:
        log_values = [_log1p(value) for value in values]
        log_mean = sum(log_values, Decimal("0")) / Decimal(n) if n else Decimal("0")
        log_var = _variance(log_values)
        parent_mean = parent.baseline_log if parent is not None else log_mean
        parent_variance = (
            parent.variance if parent is not None else max(log_var, config.variance_floor_epsilon)
        )
        tau2 = max(parent_variance, config.variance_floor_epsilon)
        sigma2 = max(log_var, config.variance_floor_epsilon)
        if n < config.minimum_support or parent is None:
            shrinkage = Decimal("1") if parent is not None else Decimal("0")
            effective = Decimal(n)
            baseline_log = parent_mean if parent is not None else log_mean
        else:
            shrinkage = tau2 / (tau2 + sigma2 / Decimal(n))
            effective = Decimal(n) + (sigma2 / tau2 if tau2 > 0 else Decimal("0"))
            baseline_log = shrinkage * parent_mean + (Decimal("1") - shrinkage) * log_mean
        baseline_mean = _expm1(baseline_log)
        stored_variance = log_var
    return BaselineParameter(
        level=level,
        context=context,
        feature=feature,
        model=model,
        n=n,
        mean=mean,
        variance=stored_variance,
        log_mean=log_mean,
        prior_mean=parent.baseline_mean if parent is not None else mean,
        prior_variance=(
            parent.variance if parent is not None else max(variance, config.variance_floor_epsilon)
        ),
        shrinkage=shrinkage,
        effective_sample=effective,
        baseline_mean=baseline_mean,
        baseline_log=baseline_log,
    )


def fit_baseline(
    vectors: Sequence[FeatureVector],
    *,
    config: BaselineConfig,
    training_manifest_hash: str,
    training_split: str,
    code_version: str,
    dependency_lock_hash: str,
    features: Sequence[str] | None = None,
    feature_schema_hash: str = "",
) -> BaselineArtifact:
    if not vectors:
        raise ValueError("baseline fitting requires at least one feature vector")
    selected = tuple(features or BASELINE_FEATURES)
    selected = tuple(
        name for name in selected if any(name in vector.features for vector in vectors)
    )
    if not selected:
        raise ValueError("no selected features are present in the training vectors")
    parameters: dict[str, dict[str, BaselineParameter]] = defaultdict(dict)
    fit_levels = tuple(level for level in CONTEXT_ORDER if level in config.contexts)
    for position, level in enumerate(fit_levels):
        keys = {context_keys(vector)[level] for vector in vectors}
        for context in sorted(keys):
            scoped = [vector for vector in vectors if context_keys(vector)[level] == context]
            for feature in selected:
                if not any(feature in vector.features for vector in scoped):
                    continue
                values = [_value_as_decimal(vector, feature) for vector in scoped]
                parent: BaselineParameter | None = None
                if position > 0:
                    coarser = fit_levels[position - 1]
                    parent_context = context_keys(scoped[0])[coarser]
                    parent = parameters.get(coarser.value, {}).get(f"{parent_context}|{feature}")
                parameters[level.value][f"{context}|{feature}"] = _fit_parameter(
                    level=level,
                    context=context,
                    feature=feature,
                    values=values,
                    parent=parent,
                    config=config,
                )
    artifact = BaselineArtifact(
        manifest=DetectionArtifactManifest(
            family="baseline",
            version=config.version,
            scope="run",
            params={
                "contexts": [level.value for level in config.contexts],
                "count_model": config.count_model,
                "quantity_model": config.quantity_model,
                "tau_method": config.tau_method,
                "features": list(selected),
                "selection": _SELECTION_VERSION,
            },
            preprocessing=("log1p", "mad_robust_scale", "delta_method"),
            calibration={},
            feature_schema_version="features.v2",
            training_manifest_hash=training_manifest_hash,
            training_split=training_split,
            code_version=code_version,
            dependency_lock_hash=dependency_lock_hash,
        ),
        parameters=parameters,
        floors={},
        minimum_support=config.minimum_support,
        feature_schema_hash=feature_schema_hash,
    )
    floors = _fit_floors(artifact, vectors, selected, config)
    parameters["_features"] = {
        name: BaselineParameter(
            level=ModelContext.GLOBAL,
            context="*",
            feature=name,
            model="marker",
            n=0,
            mean=Decimal("0"),
            variance=Decimal("0"),
            log_mean=Decimal("0"),
            prior_mean=Decimal("0"),
            prior_variance=Decimal("0"),
            shrinkage=Decimal("0"),
            effective_sample=Decimal("0"),
            baseline_mean=Decimal("0"),
            baseline_log=Decimal("0"),
        )
        for name in selected
    }
    artifact = BaselineArtifact(
        manifest=artifact.manifest,
        parameters={str(level): dict(rows) for level, rows in parameters.items()},
        floors=floors,
        minimum_support=config.minimum_support,
        feature_schema_hash=feature_schema_hash,
        model_health={
            "training_vectors": len(vectors),
            "features": len(selected),
        },
    )
    return artifact


def _parent_context(level: ModelContext) -> ModelContext:
    order = (
        ModelContext.GLOBAL,
        ModelContext.ZONE,
        ModelContext.FAMILY,
        ModelContext.FAMILY_ZONE,
        ModelContext.SKU,
        ModelContext.SKU_LOCATION,
    )
    index = order.index(level)
    return order[max(0, index - 1)]


def _fit_floors(
    artifact: BaselineArtifact,
    vectors: Sequence[FeatureVector],
    features: Sequence[str],
    config: BaselineConfig,
) -> dict[str, VarianceFloor]:
    floors: dict[str, VarianceFloor] = {}
    for feature in features:
        residuals: list[Decimal] = []
        means: list[Decimal] = []
        for vector in vectors:
            parameter = artifact.parameter(vector, feature)
            if parameter is None:
                continue
            value = _log1p(_value_as_decimal(vector, feature))
            residuals.append(value - parameter.baseline_log)
            means.append(parameter.baseline_mean)
        mad = _mad(residuals)
        robust = mad * config.robust_scale_factor
        mean_value = sum(means, Decimal("0")) / Decimal(len(means)) if means else Decimal("0")
        if _is_count_feature(feature):
            delta = Decimal(
                str(
                    math.sqrt(float(max(mean_value, Decimal("1"))))
                    / (1.0 + float(max(mean_value, Decimal("0"))))
                )
            )
        else:
            delta = config.variance_floor_epsilon
        sigma = max(robust, delta, config.variance_floor_epsilon)
        floors[feature] = VarianceFloor(
            feature=feature,
            mad=mad,
            robust_scale=config.robust_scale_factor,
            delta_method=delta,
            epsilon=config.variance_floor_epsilon,
            sigma_floor=sigma,
        )
    return floors


def baseline_artifact_hash(artifact: BaselineArtifact) -> str:
    return canonical_hash(artifact.manifest.canonical_dict(include_created_at=False))


__all__ = [
    "BASELINE_FEATURES",
    "BaselineArtifact",
    "BaselineParameter",
    "BaselineScore",
    "VarianceFloor",
    "baseline_artifact_hash",
    "context_keys",
    "fit_baseline",
]
