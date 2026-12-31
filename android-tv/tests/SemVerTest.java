package org.viora.tv;

public final class SemVerTest {
    private static void cmp(String a, String b, int expected) {
        int result = Integer.signum(new SemVer(a).compareTo(new SemVer(b)));
        if (result != expected) throw new AssertionError(a + " vs " + b);
    }
    public static void main(String[] args) {
        cmp("v0.57.0", "0.57.0", 0);
        cmp("v0.57.1", "0.57.0", 1);
        cmp("v0.56.99", "0.57.0", -1);
        cmp("v0.57.0-rc.2", "0.57.0-rc.10", -1);
        cmp("v0.57.0", "0.57.0-rc.1", 1);
        cmp("0.57.0+build.8", "0.57.0+build.9", 0);
        for (String invalid : new String[]{"", "0.57", "v00.57.0", "v0.57.0-01", "latest"}) {
            try { new SemVer(invalid); throw new AssertionError("accepted " + invalid); }
            catch (IllegalArgumentException expected) { }
        }
        System.out.println("SemVer OK");
    }
}
