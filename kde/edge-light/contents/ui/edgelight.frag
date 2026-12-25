#version 440
// Rebuild edgelight.frag.qsb after a change:
//   /usr/lib/qt6/bin/qsb --glsl "100 es,120,150" --hlsl 50 --msl 12 -o edgelight.frag.qsb edgelight.frag

layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float level;
    float band;
    float reach;
    vec2 size;       // The whole screen
    vec2 pointer;
    vec4 place;      // The part of the screen this window covers: x, y, width, height
    vec4 tint;
};

const float INSET = 8.0;
// The light is gone within the first radius of the pointer and full again at the second.
const float POINTER_INNER = 40.0;
const float POINTER_OUTER = 190.0;

float roundedBox(vec2 p, vec2 halfSize, float radius) {
    vec2 q = abs(p) - halfSize + radius;
    return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - radius;
}

// Premultiplied alpha. The distance is measured from the middle line of the band.
void main() {
    vec2 p = place.xy + qt_TexCoord0 * place.zw;
    float middle = INSET + band * 0.5;
    float d = abs(roundedBox(p - size * 0.5, size * 0.5 - middle, 26.0 + band * 0.5)) - band * 0.5;
    float core = 1.0 - smoothstep(-0.3 * band, 1.5, d);
    float glow = 0.4 * exp(-max(d, 0.0) / (0.32 * band));
    float edge = min(min(p.x, p.y), min(size.x - p.x, size.y - p.y));
    float light = max(core, glow) * (1.0 - smoothstep(reach * 0.75, reach, edge));
    light *= smoothstep(POINTER_INNER, POINTER_OUTER, distance(p, pointer));
    float noise = fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453) - 0.5;
    float a = clamp(light * level + noise / 255.0 * step(0.004, light), 0.0, 1.0);
    fragColor = vec4(tint.rgb * a, a) * qt_Opacity;
}
