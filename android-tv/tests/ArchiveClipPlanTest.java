package org.viora.tv;
public final class ArchiveClipPlanTest {
    public static void main(String[] args) {
        ArchiveClipPlan p=ArchiveClipPlan.make(100,300,285);
        if(p==null||p.from!=265||p.to!=300||p.position!=285)throw new AssertionError("middle");
        p=ArchiveClipPlan.make(100,300,300);
        if(p==null||p.position>=p.to||p.to-p.from>60)throw new AssertionError("end");
        p=ArchiveClipPlan.make(100,110,100);
        if(p==null||p.position!=100||p.to!=110)throw new AssertionError("start");
        if(ArchiveClipPlan.make(100,100,100)!=null)throw new AssertionError("empty");
        System.out.println("Archive clip plan OK");
    }
}
