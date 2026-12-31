package org.viora.tv;

import android.content.Context;
import android.graphics.Matrix;
import android.graphics.SurfaceTexture;
import android.media.MediaPlayer;
import android.net.Uri;
import android.view.Surface;
import android.view.TextureView;
import java.util.Map;

/** Texture-backed video so rounded wall cards clip the actual decoded frames. */
final class WallVideo extends TextureView implements TextureView.SurfaceTextureListener {
    interface Listener { void prepared(MediaPlayer player); void frame(); void error(); }
    private Uri source;
    private Map<String,String> headers;
    private Listener listener;
    private MediaPlayer player;
    private Surface surface;
    private boolean stopped;
    private int videoWidth, videoHeight;
    WallVideo(Context context) { super(context); setSurfaceTextureListener(this); setFocusable(false); setOpaque(false); }
    void start(Uri uri, Map<String,String> requestHeaders, Listener callback) {
        source=uri;headers=requestHeaders;listener=callback;stopped=false;
        if (isAvailable()) open(getSurfaceTexture());
    }
    private void open(SurfaceTexture texture) {
        if (stopped || source==null || player!=null || texture==null) return;
        try {
            surface=new Surface(texture); player=new MediaPlayer(); player.setSurface(surface);
            player.setOnPreparedListener(mp -> { if (!stopped) { listener.prepared(mp); mp.start(); } });
            player.setOnVideoSizeChangedListener((mp,w,h) -> { videoWidth=w;videoHeight=h; transform(); });
            player.setOnInfoListener((mp,what,extra) -> { if (!stopped && what==MediaPlayer.MEDIA_INFO_VIDEO_RENDERING_START) listener.frame(); return false; });
            player.setOnErrorListener((mp,what,extra) -> { if (!stopped) listener.error(); return true; });
            player.setDataSource(getContext(),source,headers);player.prepareAsync();
        } catch (Exception e) { if (!stopped) listener.error(); }
    }
    private void transform() {
        int w=getWidth(),h=getHeight(); if(w<=0||h<=0||videoWidth<=0||videoHeight<=0)return;
        float videoRatio=videoWidth/(float)videoHeight, viewRatio=w/(float)h;
        float sx=videoRatio>viewRatio?videoRatio/viewRatio:1f, sy=videoRatio<viewRatio?viewRatio/videoRatio:1f;
        Matrix matrix=new Matrix();matrix.setScale(sx,sy,w/2f,h/2f);setTransform(matrix);
    }
    void stop() { stopped=true; if(player!=null){try{player.release();}catch(Exception ignored){}player=null;} if(surface!=null){surface.release();surface=null;} }
    @Override public void onSurfaceTextureAvailable(SurfaceTexture t,int w,int h){open(t);}
    @Override public void onSurfaceTextureSizeChanged(SurfaceTexture t,int w,int h){transform();}
    @Override public boolean onSurfaceTextureDestroyed(SurfaceTexture t){stop();return true;}
    @Override public void onSurfaceTextureUpdated(SurfaceTexture t){}
}
