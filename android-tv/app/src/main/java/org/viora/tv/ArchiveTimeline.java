package org.viora.tv;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.view.KeyEvent;
import android.view.View;
import org.json.JSONArray;
import org.json.JSONObject;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.time.Instant;
import java.time.ZoneId;
import java.time.temporal.ChronoUnit;

/** A one-hour window of recorded segments and event markers, navigable with the TV remote. */
final class ArchiveTimeline extends View {
    interface Seek { void to(double seconds); }
    private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final JSONArray segments, events;
    private final Seek seek;
    private double selected;
    ArchiveTimeline(Context c, JSONArray segments, JSONArray events, double selected, Seek seek) {
        super(c); this.segments = segments; this.events = events; this.selected = selected; this.seek = seek; setFocusable(true); setFocusableInTouchMode(true); setContentDescription("Шкала архива. Влево и вправо: 15 секунд");
    }
    void position(double value) { selected = value; invalidate(); }
    private float x(double t, double start, float left, float width) { return left + (float)((t - start) / 3600d) * width; }
    @Override protected void onDraw(Canvas c) {
        super.onDraw(c); float density=getResources().getDisplayMetrics().density, left=12*density, width=getWidth()-24*density;
        double start = Instant.ofEpochSecond((long)selected).atZone(ZoneId.systemDefault()).truncatedTo(ChronoUnit.HOURS).toEpochSecond(); float labelY=20*density, trackY=50*density, trackH=12*density;
        p.setTextSize(13*density); p.setColor(0xffc7c7cf); SimpleDateFormat fmt=new SimpleDateFormat("HH:mm", Locale.getDefault());
        for (int i=0;i<=6;i++) { float xx=left+width*i/6f; String value=fmt.format(new Date((long)((start+i*600)*1000))); c.drawText(value, Math.min(xx,getWidth()-50*density),labelY,p); }
        p.setColor(0xff88888f); p.setStrokeWidth(density); for (int i=0;i<=60;i++) { float xx=left+width*i/60f; c.drawLine(xx,trackY-(i%10==0?10:5)*density,xx,trackY-2*density,p); }
        p.setColor(0xff414147); c.drawRoundRect(left,trackY,left+width,trackY+trackH,5*density,5*density,p);
        p.setColor(0xff3d8bff);
        for(int i=0;i<segments.length();i++){ JSONObject s=segments.optJSONObject(i); if(s==null) continue; float a=Math.max(left,x(s.optDouble("start"),start,left,width)), b=Math.min(left+width,x(s.optDouble("end"),start,left,width)); if(b>a)c.drawRoundRect(a,trackY,b,trackY+trackH,3*density,3*density,p); }
        p.setColor(0xffff9f0a);
        for(int i=0;i<events.length();i++){ JSONObject e=events.optJSONObject(i); if(e==null)continue; double t=e.optDouble("t",-1); float xx=x(t,start,left,width); if(xx>=left&&xx<=left+width)c.drawRect(xx,trackY+trackH/2,Math.min(xx+4*density,left+width),trackY+trackH,p); }
        float cursor=Math.max(left,Math.min(left+width,x(selected,start,left,width))); p.setColor(0xffffa31a);p.setStrokeWidth(2*density);c.drawLine(cursor,trackY-9*density,cursor,trackY+trackH+8*density,p);p.setColor(Color.WHITE);c.drawCircle(cursor,trackY+trackH/2,7*density,p);p.setColor(0xffffa31a);c.drawCircle(cursor,trackY+trackH/2,5*density,p);
        if(hasFocus()){p.setColor(0xff6ba5ff);p.setStyle(Paint.Style.STROKE);p.setStrokeWidth(2*density);c.drawRoundRect(1,1,getWidth()-1,getHeight()-1,8*density,8*density,p);p.setStyle(Paint.Style.FILL);}
    }
    @Override public boolean onKeyDown(int key, KeyEvent event) {
        if (key == KeyEvent.KEYCODE_DPAD_LEFT || key == KeyEvent.KEYCODE_DPAD_RIGHT) { seek.to(selected + (key == KeyEvent.KEYCODE_DPAD_LEFT ? -15 : 15)); return true; }
        return super.onKeyDown(key,event);
    }
}
