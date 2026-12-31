package org.viora.tv;

import java.math.BigInteger;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

final class SemVer implements Comparable<SemVer> {
    private static final Pattern FORMAT = Pattern.compile("^[vV]?(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)(?:-([0-9A-Za-z-]+(?:\\.[0-9A-Za-z-]+)*))?(?:\\+[0-9A-Za-z-]+(?:\\.[0-9A-Za-z-]+)*)?$");
    final BigInteger[] numbers = new BigInteger[3];
    final String[] pre;
    SemVer(String value) {
        Matcher match = FORMAT.matcher(value == null ? "" : value);
        if (!match.matches()) throw new IllegalArgumentException("Некорректная версия выпуска");
        for (int i = 0; i < 3; i++) numbers[i] = new BigInteger(match.group(i + 1));
        pre = match.group(4) == null ? new String[0] : match.group(4).split("\\.");
        for (String part : pre) if (part.matches("[0-9]+") && part.length() > 1 && part.startsWith("0")) throw new IllegalArgumentException("Некорректная версия выпуска");
    }
    public int compareTo(SemVer other) {
        for (int i = 0; i < 3; i++) { int c = numbers[i].compareTo(other.numbers[i]); if (c != 0) return c; }
        if (pre.length == 0 || other.pre.length == 0) return Integer.compare(other.pre.length == 0 ? 0 : 1, pre.length == 0 ? 0 : 1);
        for (int i = 0; i < Math.min(pre.length, other.pre.length); i++) {
            boolean a = pre[i].matches("[0-9]+"), b = other.pre[i].matches("[0-9]+");
            int c = a && b ? new BigInteger(pre[i]).compareTo(new BigInteger(other.pre[i])) : a != b ? (a ? -1 : 1) : pre[i].compareTo(other.pre[i]);
            if (c != 0) return c;
        }
        return Integer.compare(pre.length, other.pre.length);
    }
}
