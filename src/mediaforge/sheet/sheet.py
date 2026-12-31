"""A contact sheet: many moments of a video in one picture."""

from dataclasses import dataclass
from pathlib import Path
from threading import Event

from PIL import Image, ImageDraw, ImageFont

from mediaforge.errors import MediaError
from mediaforge.media.ffmpeg import Progress
from mediaforge.media.frames import Shot, grab_all_near
from mediaforge.media.output import check_output, finished_file
from mediaforge.media.packets import Checked, try_to_check
from mediaforge.media.probe import Media, probe
from mediaforge.sheet.check import a_few, check_pictures
from mediaforge.sheet.moments import spread
from mediaforge.times import format_time

_BACKGROUND = (30, 30, 30)
_TEXT = (240, 240, 240)
_TIME = (255, 230, 90)
_GAP = 4
_JPEG_LIMIT = 65_500
_CLEAR = 0.5
"""The part of each picture, from the top, that its time never covers."""

Box = tuple[int, int, int, int]


@dataclass(frozen=True)
class SheetOptions:
    columns: int = 5
    rows: int = 4
    width: int = 320
    quality: int = 90


def make_sheet(
    video: Path,
    out: Path,
    options: SheetOptions,
    *,
    overwrite: bool = False,
    on_progress: Progress | None = None,
    cancel: Event | None = None,
) -> Checked:
    """Returns what was compared with the video, and what is wrong with the sheet, if anything.

    ``on_progress`` receives how many pictures are done."""
    if min(options.columns, options.rows) < 1 or options.width < 64:
        raise MediaError("Use at least one column and one row, and a width of 64 or more.")
    media = probe(video)
    check_output(out, [video], overwrite=overwrite)
    pictures = media.of_kind("video")
    if not pictures:
        raise MediaError(f"{video.name} has no video.")
    picture = pictures[0]
    moments = spread(picture.end, options.columns * options.rows, picture.start)
    shots = grab_all_near(
        media, moments, width=options.width, on_progress=on_progress, cancel=cancel
    )
    sheet, places = compose(media, moments, shots, options)
    with finished_file(out, overwrite=overwrite) as part:
        sheet.save(part, quality=options.quality)
    there = [(shot[1], place) for shot, place in zip(shots, places, strict=True) if shot]

    def check() -> Checked:
        with Image.open(out) as saved:
            look = [(moment, saved.crop(place)) for moment, place in a_few(there)]
        labels = [moment for moment, _ in there]
        whole = len(there) == len(shots)
        return check_pictures(media, labels, look, whole=whole, top=_CLEAR, cancel=cancel)

    checked = try_to_check(check)
    if missing := shots.count(None):
        warning = (
            f"{missing} of {len(shots)} pictures are missing: the video may be damaged or cut."
        )
        checked.warnings.insert(0, warning)
    return checked


def compose(
    media: Media, moments: list[float], shots: list[Shot | None], options: SheetOptions
) -> tuple[Image.Image, list[Box]]:
    """The sheet, and where the clear part of each picture is."""
    cell_height = next(shot[0].height for shot in shots if shot is not None)
    small, large = _font(max(11, options.width // 20)), _font(max(13, options.width // 15))
    line = _height(large) + 6
    header = line * 2 + _GAP * 3
    width = options.columns * (options.width + _GAP) + _GAP
    height = header + options.rows * (cell_height + _GAP)
    if max(width, height) > _JPEG_LIMIT:
        raise MediaError("The sheet is too large. Use fewer pictures or a smaller width.")

    sheet = Image.new("RGB", (width, height), _BACKGROUND)
    draw = ImageDraw.Draw(sheet)
    for n, text in enumerate((media.path.name, describe(media))):
        shown = _fit(draw, text, large, width - _GAP * 4)
        draw.text((_GAP * 2, _GAP * 2 + n * line), shown, fill=_TEXT, font=large)

    places: list[Box] = []
    for n, (moment, shot) in enumerate(zip(moments, shots, strict=True)):
        x = _GAP + n % options.columns * (options.width + _GAP)
        y = header + n // options.columns * (cell_height + _GAP)
        places.append((x, y, x + options.width, y + round(cell_height * _CLEAR)))
        if shot is not None:
            picture, moment = shot
            sheet.paste(picture, (x, y))
        corner = (x + options.width - 4, y + cell_height - 4)
        label = format_time(moment).partition(".")[0]
        box = draw.textbbox(corner, label, font=small, anchor="rb")
        draw.rectangle((box[0] - 4, box[1] - 3, box[2] + 4, box[3] + 3), fill=(0, 0, 0))
        draw.text(corner, label, fill=_TIME, font=small, anchor="rb")
    return sheet, places


def describe(media: Media) -> str:
    picture = media.of_kind("video")[0]
    facts = [
        format_time(media.duration).partition(".")[0],
        f"{picture.width}x{picture.height}",
        f"{picture.frame_rate:.4g} fps",
        " / ".join([picture.codec, *dict.fromkeys(s.codec for s in media.of_kind("audio"))]),
        file_size(media.size),
    ]
    return "  |  ".join(facts)


def file_size(size: float) -> str:
    for unit in ("B", "KB", "MB"):
        if size < 1024:
            return f"{size:.4g} {unit}"
        size /= 1024
    return f"{size:.2f} GB"


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    # The font inside Pillow has fewer letters, so a system one comes first.
    for name in ("segoeui.ttf", "DejaVuSans.ttf", "Arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def _height(font: ImageFont.FreeTypeFont | ImageFont.ImageFont) -> int:
    box = font.getbbox("Ág")
    return int(box[3])


def _fit(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    width: int,
) -> str:
    if draw.textlength(text, font=font) <= width:
        return text
    while text and draw.textlength(text + "…", font=font) > width:
        text = text[:-1]
    return text + "…"
