package org.viora.tv;
public final class ArchivePositionTest {
    private static void check(double requested, boolean backwards, int index, double time) {
        ArchivePosition p=ArchivePosition.find(new double[]{100,200},new double[]{150,250},requested,backwards);
        if(p==null || p.index!=index || Math.abs(p.time-time)>.001)throw new AssertionError(requested+" -> "+(p==null?"null":p.index+":"+p.time));
    }
    public static void main(String[] args) {
        check(80,false,0,100);check(120,false,0,120);check(170,false,1,200);check(170,true,0,149.9);
        check(200,true,1,200);check(300,false,1,249.9);check(150,true,0,149.9);check(150,false,1,200);
        if(ArchivePosition.find(new double[0],new double[0],0,false)!=null)throw new AssertionError();
        System.out.println("Archive position OK");
    }
}
