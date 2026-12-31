package org.viora.tv;

public final class WallLayoutTest {
    static void check(boolean ok) { if (!ok) throw new AssertionError("incorrect wall layout"); }
    public static void main(String[] args) {
        WallLayout four = new WallLayout(2, 16, 3, 8);
        check(four.pages == 4 && four.first == 12 && four.next() == 0 && four.streams == 4);
        WallLayout all = new WallLayout(4, 16, 2, 25);
        check(all.cells == 16 && all.index == 0 && all.pages == 1 && all.streams == 4);
        WallLayout nine = new WallLayout(3, 16, 1, 2);
        check(nine.cells == 9 && nine.pages == 2 && nine.first == 9 && nine.streams == 2);
        WallLayout last = new WallLayout(4, 17, 1, 8);
        check(last.streams == 1 && last.first == 16 && last.next() == 0);
        WallLayout empty = new WallLayout(9, 0, -1, 0);
        check(empty.side == 2 && empty.pages == 1 && empty.index == 0 && empty.streams == 0);
        for (int count = 1; count <= 64; count++) for (int size = 2; size <= 4; size++) {
            int visited = 0, page = 0;
            do {
                WallLayout w = new WallLayout(size, count, page, 8);
                check(w.first == visited && w.streams <= 4);
                visited += Math.min(count - visited, w.cells);
                page = w.next();
            } while (page > 0);
            check(visited == count);
        }
        System.out.println("Wall layouts OK");
    }
}
