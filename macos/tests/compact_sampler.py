"""Generate paired synthetic shaders. No game files are opened."""
import secrets
import sys
from pathlib import Path


def shader(loop, sparse, sites, tag):
    lines = [f"""#include <metal_stdlib>
using namespace metal;
kernel void test_{tag}(texture2d_array<float> tex [[texture(0)]],
    device uint2 *out [[buffer(0)]], uint i [[thread_position_in_grid]]) {{
    constexpr sampler s(coord::normalized, address::clamp_to_border,
                        border_color::opaque_white, filter::linear, mip_filter::linear);
    uint mode = i % 3u, layer = (i / 3u) % 2u;
    float lod = float((i / 6u) % 7u) * 0.5f;
    float2 uv = float2(int((i / 42u) % 11u) - 1, int(i / 462u) - 1) / 8.0f;
"""]
    for site in range(sites):
        lines.append(f"""{{
    float2 coord = uv + float2({site % 4}, {site // 4}) / 16.0f;
    float value = 0;
    uint missing = 0;
    if (mode == 0) {{
        value = tex.sample(s, coord, layer, level(lod)).x;
    }} else {{
""")
        for mip in range(2):
            lines.append(f"""{{
    uint mip = uint(lod) + {mip}u;
    if ({mip}u == 0 || fract(lod) > 0) {{
        float width = float(tex.get_width(mip));
        float2 p = coord * width - 0.5f;
        float2 base = floor(p), weight = p - base;
        float acc = 0;
""")
            if loop:
                lines.append("#pragma clang loop unroll(disable)\nfor (uint c=0; c<4; ++c) {")
            for c in range(1 if loop else 4):
                if not loop:
                    lines.append(f"{{ const uint c = {c}u;")
                lines.append("""
        uint2 high = uint2(c & 1u, c >> 1u);
        bool used = all((high == 0u) | (weight > 0));
        float2 centre = (base + float2(high) + 0.5f) / width;
""")
                if sparse:
                    lines.append("""
        auto tap = tex.sparse_sample(s, centre, layer, level(float(mip)));
        float v = tap.value().x;
        if (used) missing |= uint(!tap.resident());
""")
                else:
                    lines.append("float v = tex.sample(s, centre, layer, level(float(mip))).x;")
                lines.append("""
        if (c == 0) acc = v;
        else if (used) acc = mode == 1 ? min(acc, v) : max(acc, v);
    }
""")
            lines.append(f"""
        value = {mip}u == 0 ? acc : (mode == 1 ? min(value, acc) : max(value, acc));
    }}
}}""")
        lines.append(f"""
    }}
    out[i * {sites}u + {site}u] = uint2(as_type<uint>(value), missing);
}}""")
    return "\n".join(lines) + "\n}\n"


if __name__ == "__main__":
    root = Path(sys.argv[1])
    for pair in range(4):
        tag = secrets.token_hex(8)
        for sparse in (False, True):
            for loop in (False, True):
                path = root / f"{pair}-{int(sparse)}-{int(loop)}.metal"
                path.write_text(shader(loop, sparse, 16, tag))
