package org.viora.tv;

/** A bounded remux window, expressed in the server's Unix time. */
final class ArchiveClipPlan {
    final long from, to;
    final double position;
    private ArchiveClipPlan(long from, long to, double position) { this.from=from;this.to=to;this.position=position; }
    static ArchiveClipPlan make(double start, double end, double wanted) {
        if(!Double.isFinite(start)||!Double.isFinite(end)||!Double.isFinite(wanted)||end-start<1) return null;
        double safe=Math.max(start,Math.min(wanted,end-.5));
        long from=(long)Math.floor(Math.max(start,safe-20));
        long to=(long)Math.floor(Math.min(end,safe+40));
        if(to<=from)return null;
        return new ArchiveClipPlan(from,to,Math.max(from,Math.min(safe,to-.5)));
    }
}
