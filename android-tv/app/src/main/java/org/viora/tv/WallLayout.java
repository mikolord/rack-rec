package org.viora.tv;

/** A page has up to sixteen cells and a separate budget for hardware decoders. */
final class WallLayout {
    final int side, cells, pages, index, first, streams;

    WallLayout(int selectedSide, int count, int page, int serverLimit) {
        side = selectedSide >= 2 && selectedSide <= 4 ? selectedSide : 2;
        cells = side * side;
        pages = Math.max(1, (Math.max(0, count) + cells - 1) / cells);
        index = Math.max(0, Math.min(page, pages - 1));
        first = index * cells;
        streams = Math.min(Math.max(0, count - first), Math.min(4, Math.max(0, serverLimit)));
    }

    int next() { return (index + 1) % pages; }
}
