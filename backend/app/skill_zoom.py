"""Trusted offline renderer. This file is also the standalone scripts/render.py in the skill."""
import argparse
from fractions import Fraction
import json
import math
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading

from PIL import Image, ImageChops, ImageOps, ImageStat

VERSION = 'zoom-v2'
MAX_PIXELS = 24_000_000
MAX_IMAGES = 24


def read_image(path):
    with Image.open(path, formats=('JPEG', 'PNG', 'WEBP')) as im:
        if im.width * im.height > MAX_PIXELS or min(im.size) < 64 or getattr(im, 'is_animated', False):
            raise ValueError('仅支持 64 像素以上、2400 万像素以内的静态图片。')
        return ImageOps.exif_transpose(im).convert('RGB')


def frame(im, size, scale):
    w, h = im.size
    factor = min(w / size[0], h / size[1]) / scale
    x, y = size[0] * factor / 2, size[1] * factor / 2
    return im.resize(size, Image.Resampling.BICUBIC,
                     box=(w/2-x, h/2-y, w/2+x, h/2+y))


def diff(a, b):
    return sum(ImageStat.Stat(ImageChops.difference(a, b)).mean) / 3


def inspect_inputs(paths, size):
    # At the boundary the next 210% crop should reproduce the preceding 105% crop.
    prev, errors = None, []
    thumb = (96, 54) if size[0] > size[1] else (54, 96)
    for i, path in enumerate(paths):
        im = read_image(path)
        if prev is not None:
            delta = diff(prev, frame(im, thumb, 2.10))
            if delta > 20:
                raise ValueError(f'第 {i}、{i+1} 张衔接不符，请检查先近后远的顺序和中心两倍扩图。')
            errors.append(round(delta, 3))
        prev = frame(im, thumb, 1.05)
    return errors


def verify(path, size, fps, counts, paths):
    probe = subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-of', 'json', str(path)],
                           check=True, timeout=25, capture_output=True)
    streams = json.loads(probe.stdout)['streams']
    if len(streams) != 1:
        raise ValueError('成片应只有一条视频轨。')
    v = streams[0]
    n = sum(counts)
    if ((v['width'], v['height']) != size or v['codec_name'] != 'h264' or v['pix_fmt'] != 'yuv420p'
            or Fraction(v['avg_frame_rate']) != fps or abs(float(v['duration']) - n/fps) > .5/fps):
        raise ValueError('成片编码、尺寸或时长不符。')
    raw = subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-i',str(path),
                          '-vf','scale=64:36:flags=area','-pix_fmt','rgb24','-f','rawvideo','-'],
                         timeout=80, check=True, capture_output=True).stdout
    stride = 64 * 36 * 3
    if len(raw) != n * stride:
        raise ValueError('成片未通过逐帧解码。')
    def image(i):
        return Image.frombytes('RGB', (64,36), raw[i*stride:(i+1)*stride])
    cuts, crop_errors, pos = [], [], 0
    for source, count in zip(paths, counts, strict=True):
        # The next segment's first frame is the shared endpoint, avoiding a duplicate frame.
        im = read_image(source)
        errors = []
        for index, scale in ((pos, 2.10), (min(pos + count, n - 1), 1.05)):
            expected = frame(im, size, scale).resize((64, 36), Image.Resampling.BOX)
            errors.append(round(diff(expected, image(index)), 3))
        if max(errors) > 22:
            raise ValueError('单图首尾的缩放画面与预期不符。')
        crop_errors.append(errors)
        if pos:
            cuts.append(round(diff(image(pos-1), image(pos)), 3))
        if diff(image(pos), image(pos + count - 1)) < 0.8:
            raise ValueError('检测到静止画面，请检查素材。')
        pos += count
    if max(cuts) > 25:
        raise ValueError('检测到明显跳切。')
    return dict(width=size[0], height=size[1], fps=fps, frames=n, seconds=round(n/fps, 3),
                codec='h264', images=len(counts), boundary_mae=cuts, endpoint_mae=crop_errors, version=VERSION)


def render(paths, output, width=1920, height=1080, fps=30, seconds=None):
    paths, output = list(map(Path, paths)), Path(output)
    if output.suffix.lower() != '.mp4' or output.exists():
        raise ValueError('请指定未占用的 MP4 文件名。')
    if not 2 <= len(paths) <= MAX_IMAGES:
        raise ValueError('需要 2 至 24 张按从近到远排序的连续扩图。')
    size = (width, height)
    if size not in ((1920,1080),(1080,1920),(1280,720),(720,1280)) or fps not in (24,25,30):
        raise ValueError('支持横竖屏 720p 或 1080p，帧率 24、25 或 30。')
    seconds = len(paths) if seconds is None else seconds
    if not math.isfinite(seconds) or not len(paths) * .4 <= seconds <= 30:
        raise ValueError('总时长最多 30 秒，每张图至少 0.4 秒。')
    if not all(shutil.which(tool) for tool in ('ffprobe','ffmpeg')):
        raise ValueError('请在 PATH 中安装 FFmpeg 和 ffprobe。')
    n = round(fps * seconds)
    edges = [round(i * n / len(paths)) for i in range(len(paths)+1)]
    counts = [b-a for a,b in zip(edges,edges[1:])]
    errors = inspect_inputs(paths, size)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        movie = Path(tmp)/'movie.mp4'
        cmd = ['ffmpeg','-nostdin','-loglevel','error','-f','rawvideo','-pix_fmt','rgb24',
               '-s',f'{width}x{height}','-r',str(fps),'-i','pipe:0','-an','-c:v','libx264',
               '-threads','6','-preset','fast','-crf','16','-pix_fmt','yuv420p','-movflags','+faststart',str(movie)]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL) as child:
            watchdog = threading.Timer(180, child.kill)
            watchdog.start()
            try:
                for i, (path, count) in enumerate(zip(paths,counts)):
                    im = read_image(path)
                    for j in range(count):
                        t = j / (count - 1 if i == len(paths)-1 else count)
                        child.stdin.write(frame(im, size, 2.10 * 2**(-t)).tobytes())
                child.stdin.close()
                if child.wait() != 0:
                    raise ValueError('FFmpeg 编码失败，请检查 libx264 和磁盘空间。')
            finally:
                watchdog.cancel()
                if child.poll() is None:
                    child.kill()
        report = verify(movie, size, fps, counts, paths)
        report['input_mae'] = errors
        with movie.open('rb') as src, output.open('xb') as dest:
            shutil.copyfileobj(src,dest)
        return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pictures', nargs='+')
    parser.add_argument('--output', required=True)
    parser.add_argument('--width', type=int, default=1920)
    parser.add_argument('--height', type=int, default=1080)
    parser.add_argument('--fps', type=int, default=30)
    parser.add_argument('--seconds', type=float)
    args = parser.parse_args()
    try:
        print(json.dumps(render(args.pictures, args.output, args.width, args.height, args.fps, args.seconds)))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
