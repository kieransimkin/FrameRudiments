"""Four-second native 60fps camera/rain/grouped-reveal demonstration, synthetic only."""
import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw

from framerudiments import Project, render, HydroWeatherRenderer
from framerudiments.compositor import TextBlock
from framerudiments.demo import create_demo
from framerudiments.effect_graph import EffectGraph
from framerudiments.io import write_json
from framerudiments.motion import Motion
from framerudiments.visual_style import VisualStyle


class Scene:
    def __init__(self, project):
        self.project = project
        self.motion = Motion(dict(kind='named', pattern='sway', rate=.125, interpolate=True),
                             project.base, project.clock)
        self.plate = Image.new('RGBA', (480, 270), '#102439')
        draw = ImageDraw.Draw(self.plate)
        for x in range(0, 480, 24):
            draw.line((x, 0, x, 270), fill='#4b8184', width=1)
        for y in range(0, 270, 24):
            draw.line((0, y, 480, y), fill='#4b8184', width=1)
        draw.ellipse((205, 85, 275, 155), fill='#9bf4cd')
        self.rain = HydroWeatherRenderer((480, 270), 'rain', count=1536, density=.45,
            fall_speed=12, shutter_seconds=1/60, wind=.6, seed=17, light_position=[.5, .5])
        self.ink = Image.new('RGBA', (480, 270))
        draw = ImageDraw.Draw(self.ink)
        draw.rounded_rectangle((24, 105, 456, 190), radius=20, fill='#184657aa', outline='#71a897bb', width=2)
        # A synthetic graphic fixture, not campaign artwork or a song lyric.
        style = dict(box=[35, 112, 445, 182], font_size=36, min_font_size=28, colour='#eaffdc')
        TextBlock(project, style, label='synthetic demonstration text').draw(self.ink, 'Words into light')
        self.blank = Image.new('RGBA', self.ink.size)
        self.reveal = EffectGraph(dict(nodes=[dict(id='blank', type='source'),dict(id='ink', type='source'),
            dict(id='reveal', type='transition', inputs=['blank', 'ink'], transition_style='shooting_star',
                 star_angle=8, star_colour='#89ffd0', star_brightness=.9, star_width=.12,
                 star_light_mask='bounds', feather=.055)], output='reveal'))
        self.label_styles = []
        for text, box in [('LEGACY WHOLE PIXELS', [12, 8, 468, 48]),
                          ('SUBPIXEL / SAME CONTROL', [492, 8, 948, 48]),
                          ('NATIVE FALLING RAIN', [12, 278, 468, 318]),
                          ('ONE GROUP / STAR IN, FADE OUT', [492, 278, 948, 318])]:
            self.label_styles.append((text, TextBlock(project, dict(box=box, font_size=20,
                                      min_font_size=14, colour='#f3edd6'), label='demo label')))

    def __call__(self, image, context):
        out = Image.new('RGBA', image.size, '#061321')
        value = self.motion.sample(context.source_seconds, continuous_beat=context.beat)
        settings = dict(scale=1.025+value[1]*.001, offset_x=value[0]*.009, offset_y=value[1]*.006)
        out.alpha_composite(VisualStyle(dict(settings, transform_sampling='legacy')).apply(self.plate.copy()), (0, 0))
        out.alpha_composite(VisualStyle(settings).apply(self.plate.copy()), (480, 0))
        out.alpha_composite(self.rain.render(context.source_seconds), (0, 270))
        seconds = context.source_seconds
        progress = min(1, max(0, (seconds-.35)/.95))
        ink = self.reveal.render({'blank': self.blank, 'ink': self.ink},
                                 parameter_values={('reveal', 'progress'): progress})
        fade = min(1, max(0, (3.65-seconds)/.7))
        ink.putalpha(ink.getchannel('A').point(lambda alpha: round(alpha*fade)))
        out.alpha_composite(ink, (480, 270))
        for text, block in self.label_styles:
            block.draw(out, text)
        return out

    def close(self):
        self.rain.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--font', type=Path, required=True)
    parser.add_argument('--ffmpeg', type=Path)
    parser.add_argument('--ffprobe', type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    path = create_demo(args.output/'inputs', args.font, width=960, height=540)
    data = json.loads(path.read_text(encoding='utf-8'))
    data.update(fps=60, purpose='visualiser', layers=[], identity=[], render_quality=dict(enabled=False))
    for key in ('captions', 'lyrics', 'canonical_lyrics', 'cues'):
        data.pop(key, None)
    data['audio']['fade_seconds'] = 0
    project_path = args.output/'project.json'
    # Preserve the original relative input base by using absolute references.
    for key in ('source',):
        data['audio'][key]['path'] = str(path.parent/data['audio'][key]['path'])
    if not Path(data['font']['path']).is_absolute():
        data['font']['path'] = str(path.parent/data['font']['path'])
    write_json(project_path, data)
    project = Project.load(project_path)
    scene = Scene(project)
    try:
        result = render(project, args.output/'render', scene=scene, ffmpeg=args.ffmpeg,
                        ffprobe=args.ffprobe, preset='veryfast', crf=18, progress_interval_seconds=10)
        print(json.dumps(dict(output=result['output'], verification=result['verification']['full_decode'])))
    finally:
        scene.close()


if __name__ == '__main__':
    main()
