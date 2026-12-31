package org.viora.tv;

/** Resolve a requested position against ordered recording intervals. */
final class ArchivePosition {
    final int index;
    final double time;
    private ArchivePosition(int index, double time) { this.index=index; this.time=time; }
    static ArchivePosition find(double[] starts, double[] ends, double requested, boolean backwards) {
        if (starts == null || ends == null || starts.length != ends.length || starts.length == 0 || !Double.isFinite(requested)) return null;
        int previous=-1;
        for (int i=0;i<starts.length;i++) {
            double a=starts[i],b=ends[i]; if(!Double.isFinite(a)||!Double.isFinite(b)||b<=a)continue;
            if(requested < a) {
                if(backwards && previous>=0) return new ArchivePosition(previous, Math.max(starts[previous],ends[previous]-.1));
                return new ArchivePosition(i,a);
            }
            if(requested < b) return new ArchivePosition(i,requested);
            previous=i;
        }
        if(previous<0)return null;
        return new ArchivePosition(previous,Math.max(starts[previous],ends[previous]-.1));
    }
}
