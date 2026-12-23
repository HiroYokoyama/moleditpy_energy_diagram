"""Draw a Diagram onto a matplotlib Figure, and export it.

Labels, energies, structures and barrier values are annotations placed at an
offset (in points) from their level, so dragging one changes only that
offset and the figure looks the same at any export size or resolution.

The quantity symbol is written with matplotlib's math text so its letters
can be italic (Δ*G*, Δ*G*‡) while Δ stays upright. Math text takes its fonts
from rcParams at drawing time, so everything that draws a diagram does it
inside ``rc_context(math_rc(style))``.
"""

from __future__ import annotations

import io
import logging
import re
from dataclasses import dataclass

import matplotlib
from matplotlib.font_manager import FontProperties
from matplotlib.lines import Line2D
from matplotlib.offsetbox import AnnotationBbox, OffsetImage
from matplotlib.ticker import AutoLocator, MultipleLocator

from . import model

logger = logging.getLogger(__name__)

EXPORT_FORMATS = {
    ".png": "PNG image",
    ".svg": "SVG vector image",
    ".pdf": "PDF document",
    ".tif": "TIFF image",
    ".tiff": "TIFF image",
    ".eps": "EPS vector image",
}
VECTOR_FORMATS = {".svg", ".pdf", ".eps"}
CONNECTOR_STYLES = {"dashed": (0, (4, 3)), "dotted": (0, (1, 2)), "solid": "-", "curve": "-"}
FALLBACK_FONT = "DejaVu Sans"
# Kept for callers that read the default gap.
GAP = model.Style().text_gap
MAX_TICKS = 40


@dataclass
class Draggable:
    artist: object
    item: str  # a key of model.OFFSETS
    pathway: int
    index: int
    base: tuple  # default offset in points, before the user's own

    def offset(self) -> tuple:
        if isinstance(self.artist, AnnotationBbox):
            return tuple(self.artist.xybox)
        return tuple(self.artist.xyann)

    def set_offset(self, x: float, y: float) -> None:
        if isinstance(self.artist, AnnotationBbox):
            self.artist.xybox = (x, y)
        else:
            self.artist.xyann = (x, y)

    def contains(self, event) -> bool:
        return bool(self.artist.contains(event)[0])


@dataclass
class _Movable:
    """A label or value still in its default place, free to step aside."""

    draggable: Draggable
    way: str  # "up" (labels, a peak's value), "value" (below its bar), "both" (barriers)
    flip: float = 0.0  # points, besides its own height, from below the bar to above it


@dataclass
class Rendered:
    axes: object
    draggables: list
    bars: dict  # artist -> (pathway, index)


_structure_cache: dict = {}


def structure_image(smiles: str):
    """An RGBA array of the 2D structure, or None if it cannot be drawn."""
    if smiles in _structure_cache:
        return _structure_cache[smiles]
    image = None
    try:
        from matplotlib import image as mpimg
        from rdkit import Chem
        from rdkit.Chem.Draw import rdMolDraw2D

        mol = Chem.MolFromSmiles(smiles)
        if mol is not None:
            drawer = rdMolDraw2D.MolDraw2DCairo(300, 300)
            options = drawer.drawOptions()
            options.clearBackground = False
            options.padding = 0.05
            drawer.DrawMolecule(mol)
            drawer.FinishDrawing()
            image = mpimg.imread(io.BytesIO(drawer.GetDrawingText()), format="png")
    except Exception:  # rdkit without Cairo, or an odd SMILES
        logger.debug("structure image for %r failed", smiles, exc_info=True)
        image = None
    _structure_cache[smiles] = image
    return image


#: Molecules drawn side by side with a "+" between them: SMILES never
#: contain spaces, so " + " cannot be mistaken for a charge like [NH4+].
_PLUS = re.compile(r"\s+\+\s+")
FRAGMENT_BOND = 30  # pixels per bond when molecules share one scale


def structure_parts(smiles: str) -> list:
    """The molecules of a level's structure: ``A + B`` is two, ``A.B`` one."""
    return [part.strip() for part in _PLUS.split(smiles.strip()) if part.strip()]


_fragment_cache: dict = {}


def fragment_image(smiles: str):
    """One molecule at a fixed bond length, cropped to it, or None.

    Molecules shown together share one scale, so water stays small beside
    a catalyst instead of filling the same square.
    """
    if smiles in _fragment_cache:
        return _fragment_cache[smiles]
    image = None
    try:
        from matplotlib import image as mpimg
        from rdkit import Chem
        from rdkit.Chem.Draw import rdMolDraw2D

        mol = Chem.MolFromSmiles(smiles)
        if mol is not None:
            drawer = rdMolDraw2D.MolDraw2DCairo(-1, -1)
            options = drawer.drawOptions()
            options.clearBackground = False
            options.fixedBondLength = FRAGMENT_BOND
            # Atom labels in proportion to the bonds, as journal styles draw them.
            options.fixedFontSize = round(FRAGMENT_BOND * 0.6)
            drawer.DrawMolecule(mol)
            drawer.FinishDrawing()
            image = mpimg.imread(io.BytesIO(drawer.GetDrawingText()), format="png")
    except Exception:  # rdkit without Cairo, or an odd SMILES
        logger.debug("fragment image for %r failed", smiles, exc_info=True)
        image = None
    _fragment_cache[smiles] = image
    return image


def structure_box(smiles: str, size: float, plus_style: dict):
    """The drawing of a level's structure and its height in points, or None.

    One molecule fills a square ``size`` points wide. Several, written
    ``A + B``, are drawn on one scale with a "+" between them; the largest
    one gets ``size`` points on its longer side. OffsetImage scales with the
    dpi of the figure by itself: a zoom of 1 draws one point per pixel.
    """
    from matplotlib.offsetbox import HPacker, TextArea

    parts = structure_parts(smiles)
    if len(parts) <= 1:
        image = structure_image(parts[0] if parts else smiles)
        if image is None:
            return None
        return OffsetImage(image, zoom=size / image.shape[1]), size
    images = [fragment_image(part) for part in parts]
    if any(image is None for image in images):
        return None
    longest = max(max(image.shape[:2]) for image in images)
    zoom = size / longest
    children = []
    for i, image in enumerate(images):
        if i:
            children.append(TextArea("+", textprops=plus_style))
        children.append(OffsetImage(image, zoom=zoom))
    height = max(image.shape[0] for image in images) * zoom
    return HPacker(children=children, align="center", pad=0, sep=3), height


# ------------------------------------------------------------------- text


def _pattern(family: str) -> str:
    """A font name as a fontconfig pattern, which gives '-' and ':' a meaning."""
    return re.sub(r"([-:\\])", r"\\\1", family)


def math_rc(style: model.Style) -> dict:
    """rcParams that make math text use the main font, with true italics."""
    family = _pattern(style.font_family or FALLBACK_FONT)
    return {
        "mathtext.fontset": "custom",
        "mathtext.rm": family,
        "mathtext.it": f"{family}:italic",
        "mathtext.bf": f"{family}:bold",
        "mathtext.sf": family,
        "mathtext.fallback": "stixsans",
    }


def symbol(quantity: str, italic: bool, dagger: bool = False) -> str:
    """The quantity as math text: Latin letters italic, Δ and the rest upright."""
    if "$" in quantity:
        # The user wrote their own math text; take it as it is.
        return quantity + (r"$^{\ddag}$" if dagger else "")
    parts = re.split(r"([A-Za-z]+)", quantity) if italic else [quantity]
    out = []
    for i, part in enumerate(parts):
        if not part:
            continue
        out.append(f"$\\mathit{{{part}}}$" if italic and i % 2 == 1 else part)
    text = "".join(out)
    if dagger:
        if text.endswith("}$"):
            text = text[:-1] + r"^{\ddag}$"
        else:
            text += r"$^{\ddag}$"
    return text


def axis_title(style: model.Style) -> str:
    if style.y_label:
        return style.y_label
    return f"{symbol(style.quantity, style.quantity_italic)} ({style.display_unit})"


def _family(style: model.Style, role: str) -> list:
    """The role's font, then the main font, then one that always exists.

    The main font is always in the list: math text inside this text uses it,
    and matplotlib caches laid-out math text by these properties.
    """
    families = [getattr(style, f"{role}_font"), style.font_family, FALLBACK_FONT]
    out = []
    for family in families:
        if family and family not in out:
            out.append(family)
    return out


def _color(style: model.Style, name: str, pathway_color: str) -> str:
    value = getattr(style, name)
    return pathway_color if value == model.PATHWAY_COLOR else value


def text_style(style: model.Style, role: str, pathway_color: str = "#000000") -> dict:
    """Keyword arguments for a matplotlib Text in the role's style."""
    return {
        "fontsize": getattr(style, f"{role}_size"),
        "fontfamily": _family(style, role),
        "fontweight": "bold" if getattr(style, f"{role}_bold") else "normal",
        "fontstyle": "italic" if getattr(style, f"{role}_italic") else "normal",
        "color": _color(style, f"{role}_color", pathway_color),
    }


def font_properties(style: model.Style, role: str) -> FontProperties:
    kw = text_style(style, role)
    return FontProperties(
        family=kw["fontfamily"], size=kw["fontsize"], weight=kw["fontweight"], style=kw["fontstyle"]
    )


# ----------------------------------------------------------------- drawing


def render(diagram: model.Diagram, figure) -> Rendered:
    """Clear ``figure`` and draw the diagram on it."""
    with matplotlib.rc_context(math_rc(diagram.style)):
        return _render(diagram, figure)


def _render(diagram: model.Diagram, figure) -> Rendered:
    style = diagram.style
    geometry = model.layout(diagram)
    gap = style.text_gap
    figure.clear()
    figure.set_size_inches(style.fig_width, style.fig_height)
    figure.patch.set_facecolor(style.background)
    figure.patch.set_alpha(0.0 if style.transparent else 1.0)
    ax = figure.add_subplot(111)
    ax.patch.set_facecolor(style.background)
    ax.patch.set_alpha(0.0 if style.transparent else 1.0)
    draggables: list[Draggable] = []
    movables: list[_Movable] = []
    barrier_movables: list[_Movable] = []
    bars: dict = {}

    for p_index, points in geometry.connectors:
        pathway = diagram.pathways[p_index]
        xs, ys = zip(*points)
        ax.plot(
            xs,
            ys,
            color=_color(style, "connector_color", pathway.color),
            linewidth=style.connector_linewidth,
            linestyle=CONNECTOR_STYLES.get(style.connector, "-"),
            zorder=1,
        )

    structure_points = style.structure_size * 72.0
    for g in geometry.levels:
        level = diagram.pathways[g.pathway].levels[g.index]
        if g.x1 > g.x0:
            (bar,) = ax.plot(
                [g.x0, g.x1],
                [g.y, g.y],
                color=g.color,
                linewidth=style.level_linewidth,
                solid_capstyle="butt",
                zorder=3,
                picker=6,
            )
        else:
            # A transition state drawn as the top of a curve has no bar; a
            # marker of zero size still lets a click find it.
            (bar,) = ax.plot([g.x], [g.y], marker="o", markersize=0, zorder=3, picker=6)
        bars[bar] = (g.pathway, g.index)

        peak = g.x1 <= g.x0  # a curve's transition state: nothing below it
        energy_base = (0.0, gap) if peak else (0.0, -gap)
        label_lift = gap + (style.energy_size * 1.35 if peak and level.show_energy else 0.0)
        level_movables = []
        if level.show_label and level.label:
            base = (0.0, label_lift)
            text = ax.annotate(
                level.label,
                xy=(g.x, g.y),
                xytext=_plus(base, level.label_offset),
                textcoords="offset points",
                ha="center",
                va="bottom",
                zorder=5,
                **text_style(style, "label", g.color),
            )
            draggables.append(Draggable(text, "label", g.pathway, g.index, base))
            if not any(level.label_offset):
                level_movables.append(_Movable(draggables[-1], "up"))
        if level.show_energy:
            base = energy_base
            text = ax.annotate(
                diagram.format_energy(g.y),
                xy=(g.x, g.y),
                xytext=_plus(base, level.energy_offset),
                textcoords="offset points",
                ha="center",
                va="bottom" if peak else "top",
                zorder=5,
                **text_style(style, "energy", g.color),
            )
            draggables.append(Draggable(text, "energy", g.pathway, g.index, base))
            if not any(level.energy_offset):
                # Before the label, so a value that jumps above its bar
                # pushes the label up rather than landing on it.
                flip = 0.0 if peak else 2 * gap
                way = "up" if peak else "value"
                level_movables.insert(0, _Movable(draggables[-1], way, flip))
        movables.extend(level_movables)
        if style.show_structures and level.show_structure and level.smiles:
            plus_style = text_style(style, "label", g.color)
            plus_style["fontsize"] = style.label_size * 1.3
            drawing = structure_box(level.smiles, structure_points, plus_style)
            if drawing is not None:
                content, height = drawing
                lift = label_lift + style.label_size * 1.6 + height / 2
                base = (0.0, lift)
                box = AnnotationBbox(
                    content,
                    (g.x, g.y),
                    xybox=_plus(base, level.structure_offset),
                    boxcoords="offset points",
                    frameon=False,
                    pad=0.0,
                    zorder=4,
                )
                ax.add_artist(box)
                draggables.append(Draggable(box, "structure", g.pathway, g.index, base))

    for p_index, index, x, y_from, y_to, x_from in geometry.barriers:
        level = diagram.pathways[p_index].levels[index]
        if not level.show_barrier:
            continue
        color = level.color or diagram.pathways[p_index].color
        if style.barrier_guide:
            # A dotted guide carries the reference minimum across to the arrow.
            ax.plot(
                [x_from, x],
                [y_from, y_from],
                linestyle=":",
                linewidth=0.7,
                color=color,
                solid_capstyle="butt",
                zorder=1,
            )
        ax.annotate(
            "",
            xy=(x, y_to),
            xytext=(x, y_from),
            arrowprops={
                "arrowstyle": style.barrier_arrow,
                "color": color,
                "linewidth": style.barrier_linewidth,
                "shrinkA": 0,
                "shrinkB": 0,
            },
            zorder=2,
        )
        value = diagram.format_energy(y_to - y_from)
        if style.barrier_symbol:
            value = f"{symbol(style.quantity, style.quantity_italic, dagger=True)} = {value}"
        base = (6.0, 0.0)
        text = ax.annotate(
            value,
            xy=(x, (y_from + y_to) / 2),
            xytext=_plus(base, level.barrier_offset),
            textcoords="offset points",
            ha="left",
            va="center",
            zorder=5,
            **text_style(style, "barrier", color),
        )
        draggables.append(Draggable(text, "barrier", p_index, index, base))
        if not any(level.barrier_offset):
            barrier_movables.append(_Movable(draggables[-1], "both"))

    ax.set_xlim(*geometry.x_range)
    if style.y_fixed and style.y_max > style.y_min:
        low, high = style.y_min, style.y_max
    else:
        low, high = geometry.y_range
        if style.show_structures and any(d.item == "structure" for d in draggables):
            # Room above the highest level for its drawing.
            high += (high - low) * 0.25
    ax.set_ylim(low, high)
    _axes(ax, style, low, high)
    _legend(ax, diagram)
    figure.tight_layout()
    movables.extend(barrier_movables)
    if style.avoid_overlaps and movables:
        _separate(figure, movables, draggables, list(bars))
    return Rendered(ax, draggables, bars)


# ---------------------------------------------------------------- overlaps

MAX_STEPS = 12


def _renderer(figure):
    get = getattr(figure, "_get_renderer", None)
    return get() if get is not None else figure.canvas.get_renderer()


def _overlap(a, b, pad: float = 1.0) -> float:
    """The area two boxes share, with ``pad`` pixels of air around each."""
    w = min(a.x1, b.x1) - max(a.x0, b.x0) + pad
    h = min(a.y1, b.y1) - max(a.y0, b.y0) + pad
    return w * h if w > 0 and h > 0 else 0.0


def _separate(figure, movables: list, draggables: list, bars: list) -> None:
    """Step labels and values that overlap other text or bars out of the way.

    Only items still in their default place move; one the user has dragged
    stays where it was put and is something to keep clear of. Each item takes
    the first place along its way out (up for labels, above the bar and then
    further for values) that touches nothing already placed. A value drawn
    on top of the same value at the same spot - two pathways sharing a
    level - is hidden instead, so the number is not printed twice.
    """
    renderer = _renderer(figure)
    px = figure.dpi / 72.0  # pixels per point
    moving = {id(m.draggable) for m in movables}
    obstacles = []
    for bar in bars:
        box = bar.get_window_extent(renderer)
        half = bar.get_linewidth() * px / 2
        obstacles.append(box.expanded(1.0, 1.0).padded(half) if box.width else box.padded(half))
    for d in draggables:
        if id(d) not in moving and d.artist.get_visible():
            obstacles.append(d.artist.get_window_extent(renderer))
    placed = []  # (item, text, box)
    for m in movables:
        d = m.draggable
        box = d.artist.get_window_extent(renderer)
        text = d.artist.get_text()
        if any(
            item == d.item
            and other == text
            and _overlap(box, b, 0.0) > 0.6 * box.width * box.height
            for item, other, b in placed
        ):
            d.artist.set_visible(False)
            continue
        step = max(box.height * 0.6, 2.0)
        if m.way == "up":
            shifts = [k * step for k in range(MAX_STEPS + 1)]
        elif m.way == "both":
            shifts = [0.0] + [s * k * step for k in range(1, MAX_STEPS) for s in (1, -1)]
        else:
            jump = m.flip * px + box.height
            shifts = [0.0, jump] + [jump + k * step for k in range(1, MAX_STEPS)]
            shifts += [-k * step for k in range(1, MAX_STEPS)]
        best, best_cost = 0.0, None
        for dy in shifts:
            moved = box.translated(0.0, dy)
            cost = sum(_overlap(moved, b) for b in obstacles) + sum(
                _overlap(moved, b) for _, _, b in placed
            )
            if best_cost is None or cost < best_cost:
                best, best_cost = dy, cost
            if cost == 0.0:
                break
        if best:
            x, y = d.offset()
            d.set_offset(x, y + best / px)
            box = box.translated(0.0, best)
        placed.append((d.item, text, box))


def _axes(ax, style: model.Style, low: float, high: float) -> None:
    ax.set_xticks([])
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side, shown in (("left", style.show_y_axis), ("bottom", style.show_x_axis)):
        spine = ax.spines[side]
        spine.set_visible(shown)
        spine.set_linewidth(style.axis_linewidth)
        spine.set_color(style.axis_line_color)
    title = text_style(style, "axis")
    if style.show_y_axis:
        ax.set_ylabel(axis_title(style), **title)
        ax.set_yticks(ticks(style, low, high))
        tick = text_style(style, "tick")
        labels = tick_labels(ax.get_yticks())
        ax.set_yticklabels(labels, **tick)
        ax.tick_params(
            axis="y",
            direction=style.tick_direction,
            width=style.axis_linewidth,
            color=style.axis_line_color,
        )
    else:
        ax.set_yticks([])
    if style.x_label:
        ax.set_xlabel(style.x_label, **title)
    if style.title:
        ax.set_title(style.title, **text_style(style, "title"))


def ticks(style: model.Style, low: float, high: float) -> list:
    """Tick positions inside the axis range, every ``y_step`` if one is set."""
    step = style.y_step
    if step > 0 and (high - low) / step <= MAX_TICKS:
        values = MultipleLocator(step).tick_values(low, high)
    else:
        values = AutoLocator().tick_values(low, high)
    span = high - low
    return [float(v) for v in values if low - 1e-9 * span <= v <= high + 1e-9 * span]


def tick_labels(values) -> list:
    """The axis numbers, with as many decimals as the distance between them needs."""
    values = [float(v) for v in values]
    step = min((b - a for a, b in zip(values, values[1:])), default=0.0)
    decimals = 0
    if step > 0:
        while decimals < 10 and abs(round(step, decimals) - step) > 1e-3 * step:
            decimals += 1
        # The ticks may start between multiples of the step.
        while decimals < 10 and any(abs(round(v, decimals) - v) > 1e-3 * step for v in values):
            decimals += 1
    else:
        decimals = 6
    out = []
    for value in values:
        text = f"{value:.{decimals}f}"
        if "." in text:
            text = text.rstrip("0").rstrip(".")
        out.append("0" if text == "-0" else text.replace("-", "−"))
    return out


def _legend(ax, diagram: model.Diagram) -> None:
    style = diagram.style
    visible = [p for p in diagram.pathways if p.visible and p.levels]
    if not (style.show_legend and len(visible) > 1):
        return
    handles = [Line2D([], [], color=p.color, linewidth=style.level_linewidth) for p in visible]
    ax.legend(
        handles,
        [p.name for p in visible],
        loc=style.legend_location,
        frameon=style.legend_frame,
        prop=font_properties(style, "legend"),
        labelcolor=style.legend_color,
    )


def _plus(base, extra) -> tuple:
    return (base[0] + float(extra[0]), base[1] + float(extra[1]))


def _save(diagram: model.Diagram, target, dpi: int, **kwargs) -> None:
    from matplotlib.figure import Figure

    style = diagram.style
    # Text stays text in vector files, so it can still be edited afterwards.
    rc = {"svg.fonttype": "none", "pdf.fonttype": 42, "ps.fonttype": 42, **math_rc(style)}
    with matplotlib.rc_context(rc):
        figure = Figure()
        _render(diagram, figure)
        figure.savefig(
            target,
            dpi=dpi,
            transparent=style.transparent,
            facecolor="none" if style.transparent else style.background,
            **kwargs,
        )


def export(diagram: model.Diagram, path: str, dpi: int = 300) -> None:
    """Write the diagram to ``path``; the extension picks the format."""
    import os

    ext = os.path.splitext(path)[1].lower()
    if ext not in EXPORT_FORMATS:
        raise ValueError(f"Cannot export to {ext or 'a file without an extension'}.")
    _save(diagram, path, dpi)


def png_bytes(diagram: model.Diagram, dpi: int = 300) -> bytes:
    buffer = io.BytesIO()
    _save(diagram, buffer, dpi, format="png")
    return buffer.getvalue()
