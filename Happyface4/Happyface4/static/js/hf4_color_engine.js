/* Shared deterministic series-color engine (moved from dcache_status).
   The same series name always hashes to the same preferred hue on a fixed
   wheel of 20 buckets (18 degrees apart, deterministic across engines);
   contested buckets walk golden-angle steps to a free one; beyond 20
   visible series, hue families repeat in other lightness tiers.
   Assignment is one-pass per chart state and never reshuffles already
   placed series, so series appearing or disappearing never change the
   colors of the others. Semantic palettes layer on top via `overrides`. */
(function () {
    "use strict";
    if (window.HF4Colors) {
        return;
    }

    function nameHash(str) {
        // FNV-1a, 32-bit — deterministic across JS engines
        let h = 0x811c9dc5;
        for (let i = 0; i < str.length; i++) {
            h ^= str.charCodeAt(i);
            h = Math.imul(h, 0x01000193) >>> 0;
        }
        return h >>> 0;
    }

    const BUCKET_DEG = 18;  // 20 buckets on the 360° hue wheel
    const GOLDEN = 137.508;  // degrees; walk step for contested buckets

    function bucketOf(hue) {
        return Math.floor((((hue % 360) + 360) % 360) / BUCKET_DEG);
    }

    function fmtHue(hue, tier) {
        // tier 0: regular line; tiers 1+: wheel exhausted, hue families
        // repeat in other lightness shades
        const LIGHTS = [42, 24, 66, 14, 74, 32, 58, 40];
        const lightness = LIGHTS[Math.min(tier, LIGHTS.length - 1)];
        return {
            bg: `hsla(${hue.toFixed(1)}, 65%, ${lightness}%, 0.5)`,
            border: `hsl(${hue.toFixed(1)}, 65%, ${lightness}%)`,
            width: 1.5,
        };
    }

    function seriesColor(name, state, overrides) {
        // semantic override table wins over the deterministic hash
        if (overrides && Object.prototype.hasOwnProperty.call(overrides, name)) {
            return overrides[name];
        }
        const base = nameHash(name) % 360;
        let bucket = bucketOf(base);
        for (let k = 0; k < 64; k++) {
            if (k > 0) {
                bucket = bucketOf(base + k * GOLDEN);
            }
            if (!state.buckets.has(bucket)) {
                state.buckets.add(bucket);
                return fmtHue(bucket * BUCKET_DEG + BUCKET_DEG / 2, 0);
            }
        }
        // wheel exhausted: repeat hue families in other lightness tiers
        for (let tier = 1; tier < 8; tier++) {
            for (let k = 0; k < 64; k++) {
                const b = k === 0 ? bucket : bucketOf(bucket + k * GOLDEN);
                const key = `${b}:${tier}`;
                if (!state.taken.has(key)) {
                    state.taken.add(key);
                    return fmtHue(b * BUCKET_DEG + BUCKET_DEG / 2, tier);
                }
            }
        }
        return fmtHue(bucket * BUCKET_DEG + BUCKET_DEG / 2, 7);
    }

    window.HF4Colors = {
        // per-chart allocation state for seriesColor
        seriesState: () => ({ buckets: new Set(), taken: new Set() }),
        seriesColor: seriesColor,
    };
})();
