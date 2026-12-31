package org.viora.tv;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Path;
import android.view.View;

/** Small TV navigation icons drawn locally, without external assets. */
final class TvIcon extends View {
    private final String kind;
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    TvIcon(Context context, String kind) { super(context); this.kind = kind; setFocusable(false); }
    @Override protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);
        float scale = Math.min(getWidth(), getHeight()) / 24f;
        canvas.save(); canvas.translate((getWidth() - 24 * scale) / 2, (getHeight() - 24 * scale) / 2); canvas.scale(scale, scale);
        paint.setColor(isSelected() ? Color.rgb(91,160,255) : Color.WHITE); paint.setStyle(Paint.Style.STROKE); paint.setStrokeWidth(1.7f); paint.setStrokeCap(Paint.Cap.ROUND); paint.setStrokeJoin(Paint.Join.ROUND);
        switch (kind) {
            case "view": canvas.drawRoundRect(3, 4, 21, 17, 1, 1, paint); canvas.drawLine(3, 21, 21, 21, paint); break;
            case "sites": for(int i=0;i<2;i++){int y=4+i*9;canvas.drawRoundRect(2,y,22,y+7,2,2,paint);canvas.drawLine(15,y+3.5f,18,y+3.5f,paint);} break;
            case "grid": for (int y = 0; y < 2; y++) for (int x = 0; x < 2; x++) canvas.drawRoundRect(3+x*10, 3+y*10, 11+x*10, 11+y*10, 1, 1, paint); break;
            case "archive": canvas.drawRoundRect(3, 3, 21, 21, 1, 1, paint); canvas.drawLine(8,3,8,21,paint); canvas.drawLine(16,3,16,21,paint); canvas.drawLine(3,8,8,8,paint); canvas.drawLine(3,16,8,16,paint); canvas.drawLine(16,8,21,8,paint); canvas.drawLine(16,16,21,16,paint); break;
            case "events": { Path p = new Path(); p.moveTo(5,17); p.lineTo(7,14); p.lineTo(7,10); p.cubicTo(7,3,17,3,17,10); p.lineTo(17,14); p.lineTo(19,17); p.close(); canvas.drawPath(p,paint); canvas.drawArc(9,17,15,22,0,180,false,paint); break; }
            case "sound": { Path p=new Path();p.moveTo(3,9);p.lineTo(7,9);p.lineTo(12,5);p.lineTo(12,19);p.lineTo(7,15);p.lineTo(3,15);p.close();canvas.drawPath(p,paint);canvas.drawLine(16,9,21,15,paint);canvas.drawLine(21,9,16,15,paint);break; }
            case "settings": { canvas.drawCircle(12,12,8,paint);canvas.drawCircle(12,12,3,paint);for(int i=0;i<8;i++){double a=i*Math.PI/4;canvas.drawLine(12+(float)Math.cos(a)*8,12+(float)Math.sin(a)*8,12+(float)Math.cos(a)*10.5f,12+(float)Math.sin(a)*10.5f,paint);}break; }
            case "key": canvas.drawCircle(8,8,4,paint);canvas.drawLine(11,11,20,20,paint);canvas.drawLine(16,16,18,14,paint);break;
            case "wifi": canvas.drawArc(1,3,23,21,220,100,false,paint);canvas.drawArc(5,8,19,22,220,100,false,paint);canvas.drawCircle(12,19,0.8f,paint);break;
            case "shield": { Path p=new Path();p.moveTo(12,2);p.lineTo(20,5);p.lineTo(20,11);p.cubicTo(20,16,16,20,12,22);p.cubicTo(8,20,4,16,4,11);p.lineTo(4,5);p.close();canvas.drawPath(p,paint);break; }
            case "back": canvas.drawLine(15,5,8,12,paint);canvas.drawLine(8,12,15,19,paint);break;
            case "play": { Path p=new Path();p.moveTo(8,5);p.lineTo(19,12);p.lineTo(8,19);p.close();canvas.drawPath(p,paint);break; }
            case "rewind": canvas.drawArc(3,3,21,21,0,290,false,paint);canvas.drawLine(4,4,4,9,paint);canvas.drawLine(4,9,9,9,paint);break;
            case "forward": canvas.drawArc(3,3,21,21,250,290,false,paint);canvas.drawLine(20,4,20,9,paint);canvas.drawLine(20,9,15,9,paint);break;
            case "pause": canvas.drawLine(8,5,8,19,paint);canvas.drawLine(16,5,16,19,paint);break;
            case "camera": canvas.drawRoundRect(3,7,21,19,2,2,paint);canvas.drawCircle(12,13,3,paint);canvas.drawLine(7,7,9,5,paint);canvas.drawLine(9,5,15,5,paint);canvas.drawLine(15,5,17,7,paint);break;
            default: canvas.drawCircle(12,12,8,paint);
        }
        canvas.restore();
    }
}
