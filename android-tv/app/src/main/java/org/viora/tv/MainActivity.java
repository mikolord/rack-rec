package org.viora.tv;

import android.animation.ValueAnimator;
import android.app.Activity;
import android.app.Dialog;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.graphics.Color;
import android.graphics.Typeface;
import android.text.SpannableString;
import android.text.style.ForegroundColorSpan;
import android.content.res.ColorStateList;
import android.graphics.drawable.StateListDrawable;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.drawable.GradientDrawable;
import android.media.MediaPlayer;
import android.widget.ImageView;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.text.InputType;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.GridLayout;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.VideoView;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.ArrayList;
import java.util.List;
import java.util.Collections;
import java.util.HashMap;
import java.util.Map;
import java.time.ZonedDateTime;
import java.time.LocalDateTime;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.time.format.ResolverStyle;
import java.util.TimeZone;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class MainActivity extends Activity {
    private String base = "";
    private String cookie = "";
    private LinearLayout root;
    private VideoView video;
    private String liveId;
    private String hubLiveStop;
    private String hubSite = "";
    private String hubName = "";
    private JSONObject hubCatalog;
    private String archiveDay = "";
    private final List<String> wallHubStops = new ArrayList<>();
    private final List<WallVideo> wallPlayers = new ArrayList<>();
    private final List<String> wallIds = new ArrayList<>();
    private Runnable playerBack;
    private Runnable screenBack;
    private String nvrJob;
    private String nvrEndpoint;
    private boolean nvrFlow;
    private final Handler handler = new Handler();
    private volatile int generation;
    private JSONObject state;
    private Runnable resumePlayback;
    private Runnable pendingResume;
    private final ExecutorService queue = Executors.newSingleThreadExecutor();
    private final ExecutorService images = Executors.newFixedThreadPool(3);
    private Runnable tourStep;
    private boolean touring;
    private boolean wallSound;
    private JSONObject selectedCam;
    private final Map<String, MediaPlayer> wallMedia = new HashMap<>();
    private View wallHeader, wallDock, wallFirst;
    private boolean edgeChrome;
    private boolean fullMuted = true;
    private MediaPlayer fullMedia;
    private Runnable hideControls;
    private int wallPage;
    private JSONArray archiveSegments;
    private ArchiveTimeline archiveTimeline;
    private TextView archiveClock;
    private double archiveTime;
    private int archiveIndex = -1, archiveOffset;
    private boolean archivePrepared, archiveMuted = true, archiveClip, archiveClipLoading;
    private double archiveSourceStart, archiveSourceEnd;
    private volatile int archiveSerial;
    private File archiveClipFile;
    private final ExecutorService archiveJobs = Executors.newFixedThreadPool(2);
    private final ExecutorService statusJobs = Executors.newSingleThreadExecutor();
    private Dialog activeDialog;
    private float archiveSpeed = 1f;
    private MediaPlayer archiveMedia;
    private void clearChrome() { if (hideControls != null) handler.removeCallbacks(hideControls); hideControls = null; wallHeader = null; wallDock = null; wallFirst = null; edgeChrome = false; }
    private void showChrome() {
        if (wallHeader == null || wallDock == null) return;
        boolean hidden = wallHeader.getVisibility() == View.GONE;
        wallHeader.setVisibility(View.VISIBLE); wallDock.setVisibility(View.VISIBLE); if (archiveClock != null && edgeChrome) archiveClock.setVisibility(View.VISIBLE);
        root.setPadding(edgeChrome ? 0 : dp(20), 0, edgeChrome ? 0 : dp(20), 0);
        if (hidden && wallFirst != null) wallFirst.requestFocus();
        if (hideControls != null) handler.removeCallbacks(hideControls);
        hideControls = () -> { if (wallHeader != null && wallDock != null) { if (wallFirst != null && wallDock.hasFocus()) wallFirst.requestFocus(); wallHeader.setVisibility(View.GONE); wallDock.setVisibility(View.GONE); if (archiveClock != null && edgeChrome) archiveClock.setVisibility(View.GONE); root.setPadding(0,0,0,0); } };
        handler.postDelayed(hideControls, 10000);
    }
    private String cameraCount(int n) { int last=n%10, lastTwo=n%100; String word=lastTwo>=11&&lastTwo<=14?"камер":last==1?"камера":last>=2&&last<=4?"камеры":"камер"; return n+" "+word; }
    private void setGuard(JSONObject value, View icon, TextView label) {
        JSONObject settings=value.optJSONObject("settings");String arm=settings==null?"":settings.optString("arm","");String guard="away".equals(arm)?"Охрана":"home".equals(arm)?"Дома":"off".equals(arm)?"Снято":"";
        icon.setVisibility(guard.isEmpty()?View.GONE:View.VISIBLE);label.setText(guard.isEmpty()?"":"  "+guard+"    │    ");
    }
    private void scheduleHeaderRefresh(TextView counter, View shield, TextView guard, int token, int previousCount) {
        handler.postDelayed(() -> {
            if(token!=generation||statusJobs.isShutdown())return;
            final String origin=base, session=cookie;
            statusJobs.execute(() -> {
                try {
                    HttpURLConnection c=(HttpURLConnection)new URL(origin+"/api/state").openConnection();c.setInstanceFollowRedirects(false);c.setConnectTimeout(5000);c.setReadTimeout(10000);c.setRequestProperty("Cookie",session);
                    ByteArrayOutputStream body=new ByteArrayOutputStream();try {if(c.getResponseCode()!=200)throw new Exception();try(InputStream in=c.getInputStream()){byte[] b=new byte[8192];int n;while((n=in.read(b))!=-1){if(body.size()+n>5_000_000)throw new Exception();body.write(b,0,n);}}}finally{c.disconnect();}JSONObject fresh=new JSONObject(body.toString("UTF-8"));
                    runOnUiThread(() -> {if(token!=generation)return; if(!fresh.optBoolean("authed")){counter.setText("  Требуется вход");shield.setVisibility(View.GONE);guard.setText("");return;}
                        JSONArray cameras=fresh.optJSONArray("cameras");JSONObject user=fresh.optJSONObject("user");boolean admin=user!=null&&"admin".equals(user.optString("role"));int total=0,known=0,online=0;
                        if(cameras!=null)for(int i=0;i<cameras.length();i++){JSONObject cam=cameras.optJSONObject(i);if(cam==null||!cam.optBoolean("enabled",true))continue;boolean view=admin;JSONArray rights=cam.optJSONArray("rights");if(rights!=null)for(int j=0;j<rights.length();j++)if("view".equals(rights.optString(j)))view=true;if(!view)continue;total++;if(!cam.isNull("online")){known++;if(cam.optBoolean("online"))online++;}}
                        if(total>0&&known==total){SpannableString label=new SpannableString("  ●  "+online+" из "+total+" в сети");label.setSpan(new ForegroundColorSpan(online>0?0xff32d74b:0xff88888f),2,3,0);counter.setText(label);}else counter.setText("  "+cameraCount(total)+" · проверка…");
                        setGuard(fresh,shield,guard);state=fresh;if(selectedCam!=null)selectedCam=cameraById(selectedCam.optString("id"));wallVolume();scheduleHeaderRefresh(counter,shield,guard,token,total);
                    });
                } catch(Exception e) {runOnUiThread(() -> {if(token==generation){counter.setText("  "+cameraCount(previousCount)+" · нет связи");shield.setVisibility(View.GONE);guard.setText("");scheduleHeaderRefresh(counter,shield,guard,token,previousCount);}});}
            });
        },45000);
    }
    private void wallVolume() {
        String selected = selectedCam == null ? "" : selectedCam.optString("id");
        for (Map.Entry<String,MediaPlayer> entry : wallMedia.entrySet()) { try { float volume = wallSound && entry.getKey().equals(selected) ? 1f : 0f; entry.getValue().setVolume(volume, volume); } catch (IllegalStateException ignored) { } }
    }
    private void stopTourTimer() {
        if (tourStep != null) handler.removeCallbacks(tourStep);
        tourStep = null;
    }
    private void scheduleTour() {
        if (tourStep != null) {
            handler.removeCallbacks(tourStep);
            handler.postDelayed(tourStep, 30000);
        }
    }
    private static final String MOTION_CONTROL = "viora-motion-control";
    private boolean motionControl(View view) {
        return view != null && (view instanceof Button || MOTION_CONTROL.equals(view.getTag()));
    }
    private void controlScale(View view, float scale) {
        if (!motionControl(view)) return;
        view.animate().cancel();
        if (!ValueAnimator.areAnimatorsEnabled()) {
            view.setScaleX(1f);
            view.setScaleY(1f);
            return;
        }
        view.animate().scaleX(scale).scaleY(scale).setDuration(140).start();
    }
    @Override public boolean dispatchKeyEvent(KeyEvent event) {
        int key = event.getKeyCode();
        if (key == KeyEvent.KEYCODE_DPAD_CENTER || key == KeyEvent.KEYCODE_ENTER || key == KeyEvent.KEYCODE_NUMPAD_ENTER) {
            View focused = getCurrentFocus();
            if (event.getAction() == KeyEvent.ACTION_DOWN && event.getRepeatCount() == 0) controlScale(focused, 0.97f);
            else if (event.getAction() == KeyEvent.ACTION_UP) controlScale(focused, focused != null && focused.hasFocus() ? 1.02f : 1f);
        }
        if (event.getAction() == KeyEvent.ACTION_DOWN) {
            scheduleTour();
            if (wallHeader != null && wallHeader.getVisibility() == View.GONE && event.getKeyCode() != KeyEvent.KEYCODE_BACK) { showChrome(); return true; }
            if (wallHeader != null) showChrome();
        }
        return super.dispatchKeyEvent(event);
    }
    private void awake(boolean on) {
        int flag = android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON;
        if (on) getWindow().addFlags(flag); else getWindow().clearFlags(flag);
    }
    private interface Job { void run() throws Exception; }
    private void background(Job job) { if (queue.isShutdown()) return; queue.execute(() -> { try { job.run(); } catch (Exception e) { runOnUiThread(() -> message("Ошибка: " + e.getMessage())); } }); }
    private void message(String value) { dialog(value, "Понятно", null); }
    private void dialog(String value, String accept, Runnable action) {
        if (isFinishing() || isDestroyed() || (activeDialog != null && activeDialog.isShowing())) return;
        Dialog d = new Dialog(this); activeDialog=d; d.setOnDismissListener(ignored -> { if(activeDialog==d)activeDialog=null; }); LinearLayout panel = new LinearLayout(this); panel.setOrientation(LinearLayout.VERTICAL); panel.setPadding(dp(26),dp(24),dp(26),dp(22)); panel.setBackground(surface(0xff202026,24,0xff484850));
        TextView content = text(value == null ? "Не удалось выполнить действие" : value, 20, Color.WHITE); panel.addView(content);
        LinearLayout row = new LinearLayout(this); row.setGravity(Gravity.END); LinearLayout.LayoutParams rp = new LinearLayout.LayoutParams(-1,-2);rp.topMargin=dp(18);panel.addView(row,rp);
        if (action != null) { Button cancel=new Button(this);cancel.setText("Отмена");row.addView(cancel);cancel.setOnClickListener(v -> d.dismiss()); }
        Button yes=new Button(this);yes.setText(accept);row.addView(yes);yes.setOnClickListener(v -> { d.dismiss(); if(action!=null)action.run(); });
        d.setContentView(panel); if(d.getWindow()!=null){d.getWindow().setBackgroundDrawableResource(android.R.color.transparent);d.getWindow().setLayout(Math.min(dp(560),getResources().getDisplayMetrics().widthPixels-dp(60)),-2);} d.show(); yes.requestFocus();
    }
    @Override public void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().getDecorView().getViewTreeObserver().addOnGlobalFocusChangeListener((oldFocus, newFocus) -> {
            controlScale(oldFocus, 1f);
            controlScale(newFocus, 1.02f);
        });
        File[] stale = getCacheDir().listFiles((dir, name) -> name.startsWith("archive-temp-") && name.endsWith(".mp4"));
        if (stale != null) {
            for (File file : stale) file.delete();
        }
        base = getPreferences(0).getString("server", "");
        cookie = getPreferences(0).getString("session", "");
        if (base.isEmpty()) connect();
        else load();
    }
    private void page(String title) {
        stopTourTimer(); clearChrome(); awake(false);
        generation++;
        resumePlayback = null;
        playerBack = null;
        screenBack = null;
        nvrFlow = false;
        cancelNvr();
        stopVideo();
        getWindow().getDecorView().setSystemUiVisibility(0);
        root = new LinearLayout(this); root.setOrientation(LinearLayout.VERTICAL); root.setPadding(36, 24, 36, 24); root.setBackgroundColor(0xff090a0e);
        TextView heading = new TextView(this); heading.setText(title); heading.setTextColor(Color.WHITE); heading.setTextSize(25); root.addView(heading); setContentView(root);
    }
    private Button button(LinearLayout box, String text, Runnable click) { Button b = new Button(this); b.setText(text); b.setTextSize(17); b.setAllCaps(false); b.setOnClickListener(v -> click.run()); if (box.getOrientation()==LinearLayout.VERTICAL) { LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-1,dp(52));p.setMargins(0,dp(4),0,dp(4));box.addView(b,p); } else box.addView(b); if (!root.hasFocus()) b.requestFocus(); return b; }
    private LinearLayout optionsPanel() {
        ScrollView scroll = new ScrollView(this);
        root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
        LinearLayout outer = new LinearLayout(this);
        outer.setGravity(Gravity.CENTER_HORIZONTAL);
        scroll.addView(outer);
        LinearLayout panel = new LinearLayout(this);
        panel.setOrientation(LinearLayout.VERTICAL);
        int width = Math.min(dp(700), getResources().getDisplayMetrics().widthPixels - dp(96));
        outer.addView(panel, new LinearLayout.LayoutParams(width, -2));
        if (ValueAnimator.areAnimatorsEnabled()) {
            panel.setAlpha(.45f);
            panel.setTranslationY(dp(8));
            panel.animate().translationY(0f).alpha(1f).setDuration(210).start();
        }
        return panel;
    }
    private EditText field(LinearLayout box, String hint, boolean secret) { EditText e = new EditText(this); e.setSingleLine(); e.setHint(hint); e.setTextColor(Color.WHITE); e.setHintTextColor(Color.LTGRAY); if (secret) e.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD); box.addView(e); return e; }
    private int dp(float value) { return Math.round(value * getResources().getDisplayMetrics().density); }
    private GradientDrawable surface(int color, int radius, int stroke) {
        GradientDrawable d = new GradientDrawable(); d.setColor(color); d.setCornerRadius(dp(radius));
        if (stroke != 0) d.setStroke(dp(1), stroke); return d;
    }
    private TextView text(String value, int size, int color) { TextView t = new TextView(this); t.setText(value); t.setTextColor(color); t.setTextSize(size); return t; }
    private void immersive() { getWindow().getDecorView().setSystemUiVisibility(5894 | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY); }
    private LinearLayout brandBar(String subtitle) {
        LinearLayout row = new LinearLayout(this); row.setGravity(Gravity.CENTER_VERTICAL);
        ImageView logo = new ImageView(this); logo.setImageResource(R.drawable.viora_icon); row.addView(logo, new LinearLayout.LayoutParams(dp(42), dp(42)));
        TextView name = text("Viora", 27, Color.WHITE); name.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        LinearLayout.LayoutParams np = new LinearLayout.LayoutParams(-2, -2); np.setMargins(dp(10), 0, dp(18), 0); row.addView(name, np);
        if (subtitle != null && !subtitle.isEmpty()) { TextView sub = text("│  " + subtitle, 20, Color.WHITE); sub.setSingleLine(true); sub.setEllipsize(android.text.TextUtils.TruncateAt.END); sub.setMaxWidth(getResources().getDisplayMetrics().widthPixels / 3); row.addView(sub); }
        return row;
    }
    private Button roundKey(String value) {
        Button b = new Button(this); b.setBackgroundResource(R.drawable.tv_key); b.setText(value); b.setTextSize(25); b.setAllCaps(false); b.setPadding(0,0,0,0);
        b.setMinWidth(0); b.setMinHeight(0); return b;
    }
    private void textLink(LinearLayout parent, String icon, String title, Runnable action) {
        LinearLayout link=new LinearLayout(this);link.setGravity(Gravity.CENTER_VERTICAL);link.setPadding(dp(6),dp(8),dp(14),dp(8));link.setFocusable(true);link.setClickable(true);link.setTag(MOTION_CONTROL);link.setContentDescription(title);parent.addView(link);
        TvIcon glyph=new TvIcon(this,icon);glyph.setSelected(true);link.addView(glyph,new LinearLayout.LayoutParams(dp(19),dp(19)));TextView label=text("  "+title,16,0xff68a4ff);link.addView(label);
        link.setOnFocusChangeListener((v,focused) -> link.setBackground(focused?surface(0xff25354f,18,0xff4b93ff):null));link.setOnClickListener(v -> action.run());
    }
    private void connect() {
        hubSite = ""; hubName = ""; hubCatalog = null; state = null; page(""); root.removeAllViews(); root.setBackground(new GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT, new int[]{0xff050507,0xff0c111b,0xff17171d})); immersive(); root.setPadding(dp(56), dp(36), dp(56), dp(32));
        screenBack = this::finish;
        LinearLayout header = brandBar(null); View headerSpace=new View(this);header.addView(headerSpace,new LinearLayout.LayoutParams(0,1,1));TextView serverStatus=text(base.isEmpty()?"Сервер не указан":"Проверяем сервер…",16,0xffb7b7c0);header.addView(serverStatus);root.addView(header, new LinearLayout.LayoutParams(-1, dp(50)));
        if(!base.isEmpty()){int token=generation;background(() -> {try{request("GET","/api/state",null);runOnUiThread(() -> {if(token==generation){SpannableString status=new SpannableString("Сервер  ●");status.setSpan(new ForegroundColorSpan(0xff32d74b),8,9,0);serverStatus.setText(status);}});}catch(Exception e){runOnUiThread(() -> {if(token==generation)serverStatus.setText("Сервер недоступен");});}});}
        LinearLayout body = new LinearLayout(this); body.setGravity(Gravity.CENTER_VERTICAL); root.addView(body, new LinearLayout.LayoutParams(-1, 0, 1));
        LinearLayout copy = new LinearLayout(this); copy.setOrientation(LinearLayout.VERTICAL); body.addView(copy, new LinearLayout.LayoutParams(0, -2, 6));
        TextView title = text("Вход по коду", 46, Color.WHITE); title.setTypeface(Typeface.DEFAULT, Typeface.BOLD); copy.addView(title);
        TextView guide = text("В настройках Viora выбери регистратор и открой «Пользователи и права → Android TV». Введи код для зрителя.", 18, 0xffc6c6d0); guide.setPadding(0, dp(14), dp(20), dp(25)); copy.addView(guide);
        LinearLayout slots = new LinearLayout(this); copy.addView(slots); List<TextView> digits = new ArrayList<>(); StringBuilder code = new StringBuilder();
        int width = Math.max(dp(25), Math.min(dp(56), (getResources().getDisplayMetrics().widthPixels - dp(200)) / 18));
        for (int i = 0; i < 8; i++) { TextView d = text("", 25, Color.WHITE); d.setGravity(Gravity.CENTER); LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(width, dp(66)); p.setMargins(0,0,dp(i == 3 ? 12 : 5),0); slots.addView(d,p); digits.add(d); }
        Runnable refresh = () -> { for (int i = 0; i < digits.size(); i++) { TextView d = digits.get(i); d.setText(i < code.length() ? String.valueOf(code.charAt(i)) : ""); d.setBackground(surface(i == code.length() ? 0xff102643 : 0xff25252d, 10, i == code.length() ? 0xff4b93ff : 0xff3d3d47)); } };
        refresh.run(); TextView hint = text("◷  Код действует 2 минуты", 16, 0xffa6a6b0); hint.setPadding(0,dp(16),0,dp(24)); copy.addView(hint);
        LinearLayout links = new LinearLayout(this); copy.addView(links); textLink(links,"key","Войти с паролем",this::passwordScreen); textLink(links,"wifi",base.isEmpty() ? "Указать сервер" : "Сменить сервер",this::serverScreen);
        LinearLayout pad = new LinearLayout(this); pad.setOrientation(LinearLayout.VERTICAL); pad.setGravity(Gravity.CENTER); body.addView(pad, new LinearLayout.LayoutParams(0, -2, 4));
        String[][] keys = {{"1","2","3"},{"4","5","6"},{"7","8","9"},{"⌫","0","✓"}}; int size = Math.max(dp(42), Math.min(dp(80), (getResources().getDisplayMetrics().heightPixels - dp(180)) / 4));
        Button first = null;
        for (String[] line : keys) { LinearLayout row = new LinearLayout(this); row.setGravity(Gravity.CENTER); pad.addView(row); for (String key : line) {
            Button b = roundKey(key); LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(size, size); p.setMargins(dp(5),dp(5),dp(5),dp(5)); row.addView(b,p); if (first == null) first = b;
            b.setOnClickListener(v -> { if ("⌫".equals(key)) { if (code.length() > 0) code.deleteCharAt(code.length()-1); refresh.run(); } else if ("✓".equals(key)) { if (base.isEmpty()) { serverScreen(); return; } if (code.length() != 8) { message("Введите восьмизначный код"); return; } String token = code.toString(); background(() -> { JSONObject result = request("POST", "/api/tv/pair", new JSONObject().put("code", token)); if (!result.optBoolean("ok") || cookie.isEmpty()) throw new Exception("Вход не выполнен"); getPreferences(0).edit().putString("server",base).putString("session",cookie).apply(); runOnUiThread(this::load); }); } else { if (code.length() < 8) code.append(key); refresh.run(); } });
        } }
        if (first != null) { first.setFocusableInTouchMode(true); first.requestFocus(); }
    }
    // Keep the address and password steps in the same visual language as TV pairing.
    private final class LoginForm {
        final TextView title;
        final TextView guide;
        final TextView destination;
        final LinearLayout links;
        final LinearLayout inputs;

        LoginForm(String heading, String hint) {
            page("");
            immersive();
            screenBack = MainActivity.this::connect;
            root.removeAllViews();
            root.setBackground(new GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT,
                    new int[]{0xff050507, 0xff0c111b, 0xff17171d}));
            boolean compact = getResources().getConfiguration().screenWidthDp < 1000;
            int edge = dp(compact ? 32 : 56);
            root.setPadding(edge, dp(36), edge, dp(32));
            root.addView(brandBar(null));
            LinearLayout body = new LinearLayout(MainActivity.this);
            body.setGravity(Gravity.CENTER_VERTICAL);
            root.addView(body, new LinearLayout.LayoutParams(-1, 0, 1));
            LinearLayout copy = new LinearLayout(MainActivity.this);
            copy.setOrientation(LinearLayout.VERTICAL);
            copy.setPadding(0, 0, edge, 0);
            body.addView(copy, new LinearLayout.LayoutParams(0, -2, 6));
            title = text(heading, compact ? 34 : 43, Color.WHITE);
            title.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
            copy.addView(title);
            guide = text(hint, compact ? 17 : 19, 0xffc6c6d0);
            guide.setLineSpacing(dp(2), 1f);
            guide.setPadding(0, dp(14), 0, dp(14));
            copy.addView(guide);
            destination = text("", 16, 0xffa4acbd);
            destination.setVisibility(View.GONE);
            copy.addView(destination);
            links = new LinearLayout(MainActivity.this);
            links.setPadding(0, dp(16), 0, 0);
            copy.addView(links);
            inputs = new LinearLayout(MainActivity.this);
            inputs.setOrientation(LinearLayout.VERTICAL);
            body.addView(inputs, new LinearLayout.LayoutParams(0, -2, 5));
        }

        EditText input(String label, boolean secret) {
            EditText input = field(inputs, label, secret);
            input.setId(View.generateViewId());
            input.setContentDescription(label);
            input.setTextSize(19);
            input.setHintTextColor(0xffa3aab7);
            input.setPadding(dp(20), 0, dp(20), 0);
            input.setSaveEnabled(false);
            LinearLayout.LayoutParams layout = new LinearLayout.LayoutParams(-1, dp(62));
            layout.bottomMargin = dp(14);
            input.setLayoutParams(layout);
            input.setBackground(surface(0xff20222a, 17, 0xff373b44));
            input.setOnFocusChangeListener((view, focus) ->
                    view.setBackground(focus ? surface(0xff112948, 17, 0xff5d9fff)
                                             : surface(0xff20222a, 17, 0xff373b44)));
            return input;
        }

        Button primary(String label) {
            Button button = button(inputs, label, () -> {});
            button.setId(View.generateViewId());
            button.setTextSize(19);
            button.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
            button.setTextColor(Color.WHITE);
            button.setBackground(surface(0xff2475e5, 28, 0));
            button.setOnFocusChangeListener((view, focus) -> {
                button.setTextColor(focus ? 0xff09101d : Color.WHITE);
                button.setBackground(surface(focus ? 0xfff5f8ff : 0xff2475e5, 28, 0));
            });
            button.setLayoutParams(new LinearLayout.LayoutParams(-1, dp(56)));
            return button;
        }
    }

    private void serverScreen() { serverScreen(this::connect); }

    private void serverScreen(Runnable nextStep) {
        LoginForm form = new LoginForm("Сервер Viora",
                "Введи адрес, по которому открываешь Viora на телефоне. В локальной сети подойдёт IP с портом, для удалённого входа нужен HTTPS.");
        textLink(form.links, "back", "Назад", this::connect);
        EditText address = form.input("Адрес сервера", false);
        address.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        address.setText(base);
        address.setSelection(address.length());
        Button submit = form.primary("Продолжить");
        address.setNextFocusDownId(submit.getId());
        submit.setOnClickListener(v -> {
            try {
                String next = validateServer(address.getText().toString().trim());
                if (!next.equals(base)) {
                    cookie = "";
                    getPreferences(0).edit().remove("session").apply();
                }
                base = next;
                getPreferences(0).edit().putString("server", base).apply();
                nextStep.run();
            } catch (Exception e) {
                message(e.getMessage());
            }
        });
        address.requestFocus();
    }

    private void passwordScreen() {
        if (base.isEmpty()) { serverScreen(this::passwordScreen); return; }
        LoginForm form = new LoginForm("Вход с паролем",
                "Укажи логин или подтверждённую почту и пароль своего аккаунта Viora.");
        form.destination.setText(base);
        form.destination.setVisibility(View.VISIBLE);
        textLink(form.links, "back", "Войти по коду", this::connect);
        textLink(form.links, "wifi", "Сменить сервер", () -> serverScreen(this::passwordScreen));
        EditText name = form.input("Логин или почта Viora", false);
        name.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS);
        EditText password = form.input("Пароль Viora", true);
        EditText factor = form.input("Код второго фактора", true);
        factor.setVisibility(View.GONE);
        int pageId = generation;
        Button submit = form.primary("Войти");
        name.setNextFocusDownId(password.getId());
        password.setNextFocusDownId(submit.getId());
        factor.setNextFocusDownId(submit.getId());
        submit.setOnClickListener(v -> {
            if (base.isEmpty()) { serverScreen(); return; }
            String user = name.getText().toString().trim();
            String pass = password.getText().toString();
            String code = factor.getText().toString().trim();
            if (user.isEmpty() || pass.isEmpty()) {
                (user.isEmpty() ? name : password).requestFocus();
                message("Укажите логин или подтверждённую почту и пароль Viora");
                return;
            }
            if (factor.getVisibility() == View.VISIBLE && code.isEmpty()) {
                factor.requestFocus();
                message("Введите код второго фактора");
                return;
            }
            submit.setEnabled(false);
            background(() -> {
                try {
                    JSONObject result = request("POST", "/api/login",
                            new JSONObject().put("name", user).put("password", pass).put("code", code));
                    if (result.optBoolean("needCode")) {
                        runOnUiThread(() -> {
                            if (generation != pageId) return;
                            name.setVisibility(View.GONE);
                            password.setVisibility(View.GONE);
                            form.title.setText("Подтверди вход");
                            form.guide.setText("Введи код из приложения или один из запасных кодов Viora.");
                            form.destination.setText(user + "  ·  " + base);
                            factor.setVisibility(View.VISIBLE);
                            submit.setText("Подтвердить вход");
                            factor.requestFocus();
                        });
                        return;
                    }
                    if (!result.optBoolean("ok") || cookie.isEmpty()) throw new Exception("Вход не выполнен");
                    runOnUiThread(() -> {
                        if (generation != pageId) return;
                        getPreferences(0).edit().putString("server", base).putString("session", cookie).apply();
                        password.setText("");
                        factor.setText("");
                        load();
                    });
                } finally {
                    runOnUiThread(() -> {
                        if (generation == pageId) {
                            submit.setEnabled(true);
                            factor.setText("");
                        }
                    });
                }
            });
        });
        name.requestFocus();
    }
    static String validateServer(String raw) throws Exception {
        if (raw.matches("[0-9.]+(:[0-9]{1,5})?/?")) raw = "http://" + raw;
        Uri u = Uri.parse(raw); String scheme = u.getScheme(); String host = u.getHost();
        if (host == null || u.getUserInfo() != null || u.getQuery() != null || u.getFragment() != null || (u.getPath() != null && !u.getPath().isEmpty() && !"/".equals(u.getPath()))) throw new Exception("Укажите адрес сервера без пути");
        if ("http".equalsIgnoreCase(scheme)) {
            if (!host.matches("[0-9.]+")) throw new Exception("HTTP разрешён только для локального IP");
            InetAddress ip = InetAddress.getByName(host); if (!(ip.isSiteLocalAddress() || ip.isLoopbackAddress())) throw new Exception("HTTP разрешён только для локального IP");
        } else if (!"https".equalsIgnoreCase(scheme)) throw new Exception("Используйте HTTPS или локальный HTTP");
        return raw.endsWith("/") ? raw.substring(0, raw.length() - 1) : raw;
    }
    private JSONObject request(String method, String path, JSONObject body) throws Exception {
        HttpURLConnection c = (HttpURLConnection)new URL(base + path).openConnection(); c.setInstanceFollowRedirects(false); c.setConnectTimeout(10000); c.setReadTimeout(20000); c.setRequestMethod(method); if (!cookie.isEmpty()) c.setRequestProperty("Cookie", cookie);
        if (body != null) { c.setDoOutput(true); c.setRequestProperty("Content-Type", "application/json"); c.getOutputStream().write(body.toString().getBytes(StandardCharsets.UTF_8)); }
        int status = c.getResponseCode(); String set = c.getHeaderField("Set-Cookie"); if (set != null && set.contains("=")) cookie = set.split(";", 2)[0];
        InputStream input = status < 400 ? c.getInputStream() : c.getErrorStream(); ByteArrayOutputStream out = new ByteArrayOutputStream(); byte[] buf = new byte[4096]; int n; while (input != null && (n = input.read(buf)) != -1) { out.write(buf, 0, n); if (out.size() > 5_000_000) throw new Exception("Слишком большой ответ"); } c.disconnect();
        JSONObject response = new JSONObject(out.toString("UTF-8")); if (status >= 400) throw new Exception(response.optString("error", "HTTP " + status)); return response;
    }
    private void load() {
        page("Подключение…");
        background(() -> {
            try {
                JSONObject s = request("GET", "/api/state", null);
                if (!s.optBoolean("authed")) { runOnUiThread(this::connect); return; }
                state = s; runOnUiThread(() -> wall(0));
            } catch (Exception e) {
                runOnUiThread(() -> { page("Сервер недоступен"); button(root, "Повторить", this::load); button(root, "Изменить сервер", this::connect); });
            }
        });
    }
    private String cameraTitle(JSONObject cam) {
        String title = cam.optString("name", "Камера");
        if (!hubSite.isEmpty()) return title;
        JSONArray recorders = state == null ? null : state.optJSONArray("recorders");
        if (recorders == null || recorders.length() < 2) return title;
        String id = cam.optString("recorderId", "local");
        for (int i = 0; i < recorders.length(); i++) {
            JSONObject rec = recorders.optJSONObject(i);
            if (rec != null && id.equals(rec.optString("id")) && !rec.optString("name").isEmpty())
                return title + " · " + rec.optString("name");
        }
        return title;
    }

    private String eventKind(JSONObject event) {
        JSONObject data = event.optJSONObject("data");
        if (data == null) return "Движение";
        switch (data.optString("label")) {
            case "person": return "Человек";
            case "car": return "Автомобиль";
            case "truck": return "Грузовик";
            case "bus": return "Автобус";
            case "motorcycle": return "Мотоцикл";
            case "dog": return "Собака";
            case "cat": return "Кошка";
        }
        JSONArray kinds = data.optJSONArray("objects");
        if (kinds != null) {
            switch (kinds.optString(0)) {
                case "human": return "Человек";
                case "vehicle": return "Транспорт";
                case "animal": return "Животное";
            }
        }
        return "Движение";
    }

    private boolean right(JSONObject camera, String name) { if ("admin".equals(state.optJSONObject("user").optString("role"))) return true; JSONArray a = camera.optJSONArray("rights"); if (a != null) for (int i = 0; i < a.length(); i++) if (name.equals(a.optString(i))) return true; return false; }
    private void cameras() {
        page("Viora · камеры");
        touring = false;
        screenBack = this::finish;
        resumePlayback = this::load;
        LinearLayout row = new LinearLayout(this); root.addView(row); button(row, "Видеостена", () -> wall(0)); button(row, "Обновить", this::load); button(row, "Сервер / выйти", () -> { cookie = ""; getPreferences(0).edit().remove("session").apply(); connect(); }); button(row, "Обновление приложения", this::checkUpdate);
        int width = getResources().getDisplayMetrics().widthPixels;
        int cols = width >= 1152 ? 4 : 3;
        int tileWidth = Math.max(100, (width - 100) / cols - 10);
        ScrollView scroll = new ScrollView(this); root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
        GridLayout grid = new GridLayout(this); grid.setColumnCount(cols); scroll.addView(grid);
        JSONArray cameras = state.optJSONArray("cameras"); if (cameras == null || cameras.length() == 0) { TextView t = new TextView(this); t.setTextColor(Color.WHITE); t.setText("Нет доступных камер"); grid.addView(t); return; }
        for (int i = 0; i < cameras.length(); i++) {
            JSONObject cam = cameras.optJSONObject(i); if (cam == null) continue;
            LinearLayout tile = new LinearLayout(this); tile.setOrientation(1); tile.setPadding(5, 5, 5, 5); grid.addView(tile);
            ImageView image = new ImageView(this); image.setBackgroundColor(Color.rgb(38, 48, 69)); image.setScaleType(ImageView.ScaleType.CENTER_CROP); tile.addView(image, new LinearLayout.LayoutParams(tileWidth, tileWidth * 9 / 16));
            Button b = new Button(this); b.setText(cameraTitle(cam)); b.setWidth(tileWidth); b.setSingleLine(true); b.setEllipsize(android.text.TextUtils.TruncateAt.END); b.setAllCaps(false); b.setOnClickListener(v -> cameraMenu(cam)); tile.addView(b);
            if (right(cam, "view")) thumbnail(cam.optString("id"), image, generation);
        }
    }
    private void thumbnail(String id, ImageView image, int page) {
        final String site = hubSite;
        if (!site.isEmpty() && !HubPaths.site(site)) return;
        if (!id.matches("[0-9a-f]{8}") || page != generation || images.isShutdown()) return;
        if (image.getVisibility() != View.VISIBLE) {
            handler.postDelayed(() -> thumbnail(id, image, page), 15000);
            return;
        }
        final String origin = base, session = cookie;
        images.execute(() -> {
            if (page != generation) return;
            HttpURLConnection c = null;
            try {
                c = (HttpURLConnection)new URL(origin + (site.isEmpty() ? "/api/" : "/api/hub/sites/" + site + "/") + "cameras/" + id + "/snapshot.jpg").openConnection();
                c.setInstanceFollowRedirects(false); c.setConnectTimeout(5000); c.setReadTimeout(10000);
                c.setRequestProperty("Cookie", session);
                if (c.getResponseCode() == 200) {
                    ByteArrayOutputStream body = new ByteArrayOutputStream();
                    try (InputStream in = c.getInputStream()) {
                        int n; byte[] buf = new byte[16384];
                        while ((n = in.read(buf)) != -1) {
                            if (page != generation || body.size() + n > 5000000) return;
                            body.write(buf, 0, n);
                        }
                    }
                    byte[] data = body.toByteArray();
                    BitmapFactory.Options options = new BitmapFactory.Options();
                    options.inJustDecodeBounds = true;
                    BitmapFactory.decodeByteArray(data, 0, data.length, options);
                    if (options.outWidth < 1 || options.outHeight < 1 || options.outWidth > 16384 || options.outHeight > 16384) return;
                    options.inJustDecodeBounds = false;
                    options.inSampleSize = 1;
                    while (options.outWidth / options.inSampleSize > 960 || options.outHeight / options.inSampleSize > 540) options.inSampleSize *= 2;
                    Bitmap bitmap = BitmapFactory.decodeByteArray(data, 0, data.length, options);
                    if (bitmap != null) runOnUiThread(() -> { if (page == generation) image.setImageBitmap(bitmap); });
                }
            } catch (Exception ignored) {
            } finally {
                if (c != null) c.disconnect();
                if (page == generation) handler.postDelayed(() -> thumbnail(id, image, page), 15000);
            }
        });
    }
    private GradientDrawable wallBorder(boolean focused) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(Color.TRANSPARENT);
        shape.setStroke(dp(focused ? 4 : 1), focused ? 0xff3d8bff : 0xff303035);
        shape.setCornerRadius(dp(12));
        return shape;
    }
    private String wallPreference() { return hubSite.isEmpty() ? "wallSide" : "wallSide_" + hubSite; }
    private void wall(int pageNumber) {
        List<JSONObject> available = new ArrayList<>();
        final String site = hubSite;
        final boolean remote = !site.isEmpty();
        if (remote && (!HubPaths.site(site) || hubCatalog == null || !site.equals(hubCatalog.optString("id")))) {
            hubCameras(); return;
        }
        JSONArray all = (remote ? hubCatalog : state).optJSONArray("cameras");
        if (all != null) for (int i = 0; i < all.length(); i++) {
            JSONObject cam = all.optJSONObject(i);
            if (cam != null && cam.optBoolean("enabled", true) && HubPaths.camera(cam.optString("id"))
                    && (remote ? hubRight(cam, "view") : right(cam, "view"))) available.add(cam);
        }
        WallLayout layout = new WallLayout(getPreferences(0).getInt(wallPreference(), 2),
                available.size(), pageNumber, remote ? 4 : state.optInt("liveLimit", 8));
        final int index = layout.index, pages = layout.pages, side = layout.side;
        if (pages <= 1) touring = false;
        page(""); root.removeAllViews(); root.setPadding(dp(20),0,dp(20),0); root.setBackgroundColor(Color.BLACK);
        wallPage = index;
        JSONObject recorderSettings = state.optJSONObject("settings"); String recorderName = recorderSettings == null ? "" : recorderSettings.optString("name", ""); LinearLayout header = brandBar(remote ? hubName : recorderName.isEmpty() ? "Регистратор" : recorderName);
        header.setGravity(Gravity.CENTER_VERTICAL); int online = 0, known = 0; for (JSONObject c : available) if (!c.isNull("online")) { known++; if (c.optBoolean("online")) online++; }
        TextView counter = text("",15,0xffaaaab3); if (known == available.size() && known > 0) { SpannableString count = new SpannableString("  ●  " + online + " из " + available.size() + " в сети"); count.setSpan(new ForegroundColorSpan(online > 0 ? 0xff32d74b : 0xff88888f),2,3,0); counter.setText(count); } else counter.setText("  " + cameraCount(available.size()) + " · проверка…"); header.addView(counter); View gap = new View(this); header.addView(gap,new LinearLayout.LayoutParams(0,1,1));
        TvIcon shield = new TvIcon(this,"shield"); header.addView(shield,new LinearLayout.LayoutParams(dp(19),dp(19))); TextView guardText=text("",16,0xffc7c7cf);header.addView(guardText); if (remote) { shield.setVisibility(View.GONE); guardText.setText("Viora Hub    │    "); }
        else setGuard(state,shield,guardText);
        TextView clock = text(android.text.format.DateFormat.format("HH:mm", System.currentTimeMillis()).toString(),22,Color.WHITE); header.addView(clock); root.addView(header,new LinearLayout.LayoutParams(-1,dp(56))); wallHeader = header;
        int clockToken = generation; Runnable updateTime = new Runnable() { public void run() { if (clockToken == generation && wallHeader == header) { clock.setText(android.text.format.DateFormat.format("HH:mm", System.currentTimeMillis())); handler.postDelayed(this,30000); } } }; handler.postDelayed(updateTime,30000);
        if (remote) scheduleHubRefresh(site, counter, clockToken);
        else scheduleHeaderRefresh(counter,shield,guardText,clockToken,available.size());
        screenBack = remote ? this::hubSitesScreen : this::finish;
        if (available.isEmpty()) {
            TextView empty = new TextView(this); empty.setText("Нет доступных камер для просмотра");
            empty.setTextColor(Color.WHITE); empty.setTextSize(20); root.addView(empty);
            if (hasHubSites()) button(root, "Объекты Hub", this::hubSitesScreen);
            if (!remote) button(root, "Камеры", this::cameras);
            return;
        }
        awake(true);
        getWindow().getDecorView().setSystemUiVisibility(5894 | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
        resumePlayback = () -> wall(index);
        int token = generation;
        int limit = layout.streams;
        LinearLayout rows = new LinearLayout(this); rows.setOrientation(LinearLayout.VERTICAL);
        root.addView(rows, new LinearLayout.LayoutParams(-1, 0, 1));
        for (int row = 0; row < side; row++) {
            LinearLayout line = new LinearLayout(this); line.setOrientation(LinearLayout.HORIZONTAL);
            rows.addView(line, new LinearLayout.LayoutParams(-1, 0, 1));
            for (int col = 0; col < side; col++) {
                int slot = row * side + col, position = layout.first + slot;
                FrameLayout cell = new FrameLayout(this);
                LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, -1, 1); lp.setMargins(5, 5, 5, 5); line.addView(cell, lp);
                cell.setBackground(surface(0xff17171b,12,0)); cell.setClipToOutline(true);
                if (position >= available.size()) continue;
                JSONObject cam = available.get(position); String id = cam.optString("id");
                if (!id.matches("[0-9a-f]{8}")) continue;
                ImageView preview = new ImageView(this); preview.setScaleType(ImageView.ScaleType.CENTER_CROP);
                cell.addView(preview, new FrameLayout.LayoutParams(-1, -1));
                TextView label = new TextView(this); JSONObject rec = cam.optJSONObject("rec"); boolean recording = remote ? cam.optBoolean("recording") : rec != null && "recording".equals(rec.optString("state")); SpannableString cameraName = new SpannableString((recording ? "●  " : "") + cameraTitle(cam)); if (recording) cameraName.setSpan(new ForegroundColorSpan(0xffff453a),0,1,0); label.setText(cameraName); label.setTextSize(side == 2 ? 20 : 15); label.setTextColor(Color.WHITE); label.setPadding(dp(12), dp(28), dp(12), dp(8)); label.setSingleLine(true); label.setEllipsize(android.text.TextUtils.TruncateAt.END); label.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,new int[]{0x00000000,0xdd000000}));
                cell.addView(label, new FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM));
                TextView status = new TextView(this); status.setText(slot < limit ? "Подключение…" : "◉ Снимок"); status.setTextSize(side == 2 ? 15 : 12); status.setTextColor(Color.WHITE); status.setPadding(dp(10), dp(4), dp(10), dp(8)); status.setSingleLine(true);
                cell.addView(status, new FrameLayout.LayoutParams(-2, -2, Gravity.BOTTOM | Gravity.END));
                cell.setFocusable(true); cell.setClickable(true); cell.setContentDescription(cameraTitle(cam)); cell.setForeground(wallBorder(false));
                cell.setOnFocusChangeListener((v, focused) -> { cell.setForeground(wallBorder(focused)); if (focused) { selectedCam = cam; wallVolume(); } });
                cell.setOnClickListener(v -> { if (remote) hubLive(cam); else live(cam, () -> wall(index)); });
                if (remote) cell.setOnLongClickListener(v -> { hubCamera(cam); return true; });
                if (slot == 0) { wallFirst = cell; selectedCam = cam; cell.requestFocus(); }
                thumbnail(id, preview, token);
                if (slot >= limit) continue;
                WallVideo player = new WallVideo(this);
                cell.addView(player, 0, new FrameLayout.LayoutParams(-1, -1, Gravity.CENTER));
                wallPlayers.add(player);
                final String livePath = (remote ? "/api/hub/sites/" + site + "/" : "/api/") + "cameras/" + id + "/live";
                if (remote) wallHubStops.add(livePath + "/stop"); else wallIds.add(id);
                Runnable release = () -> { if (remote) stopHubLive(livePath + "/stop"); else stopLive(id); };
                background(() -> {
                    try {
                        if (generation != token) return;
                        JSONObject result = request("POST", livePath, new JSONObject().put("quality", "sub"));
                        String path = result.getString("url");
                        if (remote ? !HubPaths.live(site, id, path) : !path.matches("/live/" + id + "(-s)?/index\\.m3u8")) throw new Exception("Неверный поток");
                        runOnUiThread(() -> {
                            if (generation != token) return;
                            Map<String,String> headers = new HashMap<>(); headers.put("Cookie", cookie);
                            final boolean[] finished = {false};
                            player.start(Uri.parse(base + path), headers, new WallVideo.Listener() {
                                public void prepared(MediaPlayer mp) { if (generation == token) { wallMedia.put(id,mp); wallVolume(); } }
                                public void frame() { if (generation == token) { finished[0]=true; preview.setVisibility(View.INVISIBLE); status.setText(""); status.setVisibility(View.GONE); } }
                                public void error() { finished[0]=true; player.post(player::stop); if (generation == token) { wallMedia.remove(id); preview.setVisibility(View.VISIBLE); status.setVisibility(View.VISIBLE); status.setText("Снимок · видео недоступно"); release.run(); } }
                            });
                            handler.postDelayed(() -> { if (generation == token && !finished[0]) { finished[0] = true; player.stop(); wallMedia.remove(id); preview.setVisibility(View.VISIBLE); status.setText("Снимок · видео недоступно"); release.run(); } }, 20000);
                        });
                    } catch (Exception e) {
                        runOnUiThread(() -> { if (generation == token) status.setText("Снимок · поток недоступен"); });
                    }
                });
            }
        }
        LinearLayout holder = new LinearLayout(this); holder.setGravity(Gravity.CENTER); root.addView(holder,new LinearLayout.LayoutParams(-1,dp(88))); wallDock = holder;
        LinearLayout nav = new LinearLayout(this); nav.setPadding(dp(6),dp(5),dp(6),dp(5)); nav.setGravity(Gravity.CENTER); nav.setBackground(surface(0xff1d1d21, 40, 0xff48484d)); holder.addView(nav);
        dockButton(nav, "view", "Просмотр", () -> { if (hideControls != null) hideControls.run(); });
        dockButton(nav, "grid", "Сетка", () -> gridOptions(layout));
        if (remote || hasHubSites()) dockButton(nav, "sites", "Объекты", this::hubSitesScreen);
        dockButton(nav, "archive", "Архив", () -> { JSONObject cam = selectedCam; if (cam == null || !(remote ? hubRight(cam,"archive") : right(cam,"archive"))) message("Нет доступа к архиву этой камеры"); else days(cam); });
        dockButton(nav, "events", "События", this::eventsScreen);
        final LinearLayout[] soundItem = new LinearLayout[1]; soundItem[0] = dockButton(nav, "sound", wallSound ? "Звук вкл." : "Звук", () -> { wallSound = !wallSound; wallVolume(); ((TextView)soundItem[0].getChildAt(1)).setText(wallSound ? "Звук вкл." : "Звук"); });
        dockButton(nav, "settings", "Настройки", () -> wallSettings(layout));
        showChrome(); startTour(layout, token);
    }
    private LinearLayout dockButton(LinearLayout dock, String icon, String title, Runnable action) {
        LinearLayout item = new LinearLayout(this); item.setOrientation(LinearLayout.VERTICAL); item.setGravity(Gravity.CENTER); item.setFocusable(true); item.setClickable(true); item.setTag(MOTION_CONTROL); item.setContentDescription(title);
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(dp(108),dp(68)); p.setMargins(dp(2),0,dp(2),0); dock.addView(item,p);
        TvIcon glyph = new TvIcon(this, icon); item.addView(glyph,new LinearLayout.LayoutParams(dp(25),dp(25)));
        TextView label = text(title,14,Color.WHITE); label.setGravity(Gravity.CENTER); item.addView(label);
        boolean active = ("view".equals(icon) && getPreferences(0).getInt(wallPreference(),2) == 2) || ("grid".equals(icon) && getPreferences(0).getInt(wallPreference(),2) > 2);
        if (active) { item.setBackground(surface(0xff38383e,35,0)); glyph.setSelected(true); label.setTextColor(0xff68a4ff); }
        item.setOnFocusChangeListener((v, focused) -> { item.setBackground(focused || active ? surface(0xff424249,35,0) : null); glyph.setSelected(focused || active); glyph.invalidate(); label.setTextColor(focused || active ? 0xff68a4ff : Color.WHITE); });
        item.setOnClickListener(v -> action.run()); return item;
    }
    private void gridOptions(WallLayout layout) {
        page("Сетка камер"); immersive(); screenBack = () -> wall(layout.index); LinearLayout panel=optionsPanel();
        TextView hint = text("Выберите количество камер на экране", 19, 0xffb7b7c0); panel.addView(hint);
        for (int n = 2; n <= 4; n++) { final int side = n; button(panel, n + " × " + n + "   ·   " + n*n + (n == 2 ? " камеры" : " камер"), () -> { getPreferences(0).edit().putInt(wallPreference(),side).apply(); wall(layout.first / (side*side)); }); }
        if (layout.pages > 1) { button(panel,"Предыдущая страница",() -> wall((layout.index + layout.pages - 1) % layout.pages)); button(panel,"Следующая страница",() -> wall(layout.next())); button(panel,touring ? "Выключить тур" : "Тур · каждые 30 с",() -> { touring = !touring; wall(layout.index); }); }
        button(panel,"Назад",() -> wall(layout.index));
    }
    private void wallSettings(WallLayout layout) {
        page("Настройки"); immersive(); screenBack = () -> wall(layout.index); LinearLayout panel=optionsPanel();
        button(panel,"Сетка и страницы",() -> gridOptions(layout));
        button(panel,"Обновить список камер",hubSite.isEmpty() ? this::load : this::hubCameras);
        button(panel,"Обновление приложения",this::checkUpdate);
        button(panel,"Сменить сервер или выйти",() -> { cookie = ""; getPreferences(0).edit().remove("session").apply(); connect(); });
        button(panel,"Назад",() -> wall(layout.index));
    }
    private Button wallButton(LinearLayout nav, String text, Runnable action) {
        Button b = button(nav, text, action);
        b.setTextSize(16); b.setAllCaps(false); b.setSingleLine(true);
        return b;
    }
    private void startTour(WallLayout layout, int token) {
        stopTourTimer();
        if (!touring || layout.pages == 1) return;
        tourStep = () -> { if (generation == token && touring) wall(layout.next()); };
        scheduleTour();
    }
    private void cameraMenu(JSONObject cam) {
        page(cameraTitle(cam)); screenBack=() -> wall(wallPage); int page = generation;
        if (right(cam, "view")) button(root, "Прямой эфир", () -> live(cam));
        if (right(cam, "archive")) {
            button(root, "Архив Viora", () -> days(cam));
            addNvrAction(root, cam, page);
        }
        button(root, "Назад к камерам", () -> wall(wallPage));
    }
    private void cancelNvr() {
        String id = nvrJob, endpoint = nvrEndpoint; nvrJob = null; nvrEndpoint = null;
        if (endpoint != null && HubPaths.job(id)) deleteNvr(endpoint, id);
    }
    private void deleteNvr(String endpoint, String id) {
        background(() -> { try { request("DELETE", endpoint + "/" + id, null); } catch (Exception ignored) { } });
    }
    private void nvrScreen(JSONObject cam, JSONObject cap) {
        selectedCam = cam; objectPage("Архив регистратора"); nvrFlow = true;
        screenBack = () -> { if (hubSite.isEmpty()) cameraMenu(cam); else hubCamera(cam); };
        LinearLayout form = optionsPanel();
        String zone = ZoneId.systemDefault().getId();
        String clock = "dahua".equals(cap.optString("family")) ? "Время по часам регистратора" : "Часовой пояс телевизора · " + zone;
        TextView note = text(cameraTitle(cam) + "   ·   " + clock, 18, 0xffc7c7cf);
        note.setPadding(dp(6),dp(10),dp(6),dp(15)); form.addView(note);
        objectRow(form, "Последняя минута", "До 60 секунд без звука", "play", true,
                () -> nvrStart(cam, cap, ZonedDateTime.now().minusMinutes(1)));
        objectRow(form, "5 минут назад", "Воспроизвести одну минуту", "rewind", true,
                () -> nvrStart(cam, cap, ZonedDateTime.now().minusMinutes(5)));
        objectRow(form, "Выбрать дату и время", "Открыть архив за другой день", "archive", true, () -> nvrManual(cam, cap));
        objectRow(form, "Назад", "Вернуться к камере", "back", true, screenBack);
    }
    private void nvrManual(JSONObject cam, JSONObject cap) {
        objectPage("Дата и время регистратора"); nvrFlow=true; screenBack=() -> nvrScreen(cam,cap); LinearLayout form=optionsPanel();
        TextView hint=text("Местное время телевизора: " + ZoneId.systemDefault().getId() + ("dahua".equals(cap.optString("family")) ? ". Для Dahua сверяйте часы регистратора." : ""),18,0xffc6c6d0);form.addView(hint);
        EditText input=field(form,"ГГГГ-ММ-ДД ЧЧ:ММ",false); DateTimeFormatter fmt=DateTimeFormatter.ofPattern("uuuu-MM-dd HH:mm",Locale.US).withResolverStyle(ResolverStyle.STRICT);input.setText(ZonedDateTime.now().minusMinutes(1).format(fmt));
        LinearLayout row=new LinearLayout(this);form.addView(row);
        button(row,"− день",() -> shiftDate(input,fmt,-1440));button(row,"+ день",() -> shiftDate(input,fmt,1440));button(row,"− час",() -> shiftDate(input,fmt,-60));button(row,"+ час",() -> shiftDate(input,fmt,60));
        button(form,"Получить минуту",() -> { try { LocalDateTime value=LocalDateTime.parse(input.getText().toString().trim(),fmt); ZonedDateTime selected=value.atZone(ZoneId.systemDefault()); dialog("Начало: "+selected.format(DateTimeFormatter.ofPattern("dd.MM.yyyy HH:mm"))+" · "+ZoneId.systemDefault().getId()+"\nПолучить одну минуту?","Получить",() -> nvrStart(cam,cap,selected)); } catch(Exception e) { message("Укажите дату и время в формате ГГГГ-ММ-ДД ЧЧ:ММ"); } });
        button(form,"Назад",() -> nvrScreen(cam,cap));
    }
    private void shiftDate(EditText input, DateTimeFormatter fmt, int minutes) { try { input.setText(LocalDateTime.parse(input.getText().toString().trim(),fmt).plusMinutes(minutes).format(fmt)); } catch(Exception e) { message("Укажите дату и время в формате ГГГГ-ММ-ДД ЧЧ:ММ"); } }
    private void nvrStart(JSONObject cam, JSONObject cap, ZonedDateTime start) {
        objectPage("Архив регистратора"); nvrFlow = true; screenBack = () -> nvrScreen(cam, cap);
        TextView note = new TextView(this); note.setTextColor(Color.WHITE); note.setTextSize(20); note.setText("Получаем фрагмент. Нажмите Назад для отмены."); root.addView(note);
        button(root, "Отмена", () -> nvrScreen(cam, cap));
        final int token = generation; final String endpoint = HubPaths.nvr(hubSite, cam.optString("id"));
        if (endpoint == null) { nvrError(cam, cap, "Выбери камеру повторно"); return; }
        ZonedDateTime from = start.withNano(0); int seconds = Math.max(1, Math.min(60, cap.optInt("maxSeconds", 60)));
        background(() -> {
            try {
                JSONObject body = new JSONObject().put("from", from.format(DateTimeFormatter.ISO_OFFSET_DATE_TIME)).put("to", from.plusSeconds(seconds).format(DateTimeFormatter.ISO_OFFSET_DATE_TIME));
                String job = request("POST", endpoint, body).getString("job");
                if (!HubPaths.job(job)) throw new Exception("Неверный ответ регистратора");
                if (token != generation) { try { request("DELETE", endpoint + "/" + job, null); } catch (Exception ignored) { } return; }
                runOnUiThread(() -> { if (token != generation) { deleteNvr(endpoint, job); return; } nvrJob = job; nvrEndpoint = endpoint; nvrPoll(cam, cap, endpoint, job, token); });
            } catch (Exception e) { runOnUiThread(() -> { if (token == generation) nvrError(cam, cap, e.getMessage()); }); }
        });
    }
    private void nvrPoll(JSONObject cam, JSONObject cap, String endpoint, String job, int token) {
        handler.postDelayed(() -> {
            if (token != generation || !job.equals(nvrJob)) return;
            background(() -> {
                try {
                    JSONObject result = request("GET", endpoint + "/" + job, null);
                    runOnUiThread(() -> {
                        if (token != generation || !job.equals(nvrJob)) return;
                        String status = result.optString("state");
                        if ("working".equals(status)) nvrPoll(cam, cap, endpoint, job, token);
                        else if ("ready".equals(status)) play(base + endpoint + "/" + job + "/video", () -> nvrScreen(cam, cap), null);
                        else nvrError(cam, cap, result.optString("error", "Не удалось получить запись"));
                    });
                } catch (Exception e) { runOnUiThread(() -> { if (token == generation) nvrError(cam, cap, e.getMessage()); }); }
            });
        }, 1000);
    }
    private void nvrError(JSONObject cam, JSONObject cap, String error) {
        objectPage("Архив регистратора"); nvrFlow = true; screenBack = () -> nvrScreen(cam, cap);
        TextView text = new TextView(this); text.setTextColor(Color.WHITE); text.setTextSize(20); text.setText(error == null || error.isEmpty() ? "Не удалось получить запись" : error); root.addView(text);
        button(root, "Назад", () -> nvrScreen(cam, cap));
    }
    private boolean hasHubSites() {
        JSONObject hub = state == null ? null : state.optJSONObject("hub");
        JSONArray sites = hub == null ? null : hub.optJSONArray("sites");
        return sites != null && sites.length() > 0;
    }
    private boolean hubRight(JSONObject camera, String name) {
        JSONArray rights = camera.optJSONArray("rights");
        if (rights != null) for (int i = 0; i < rights.length(); i++) if (name.equals(rights.optString(i))) return true;
        return false;
    }
    private void objectPage(String title) {
        page(""); immersive(); root.removeAllViews(); root.setPadding(dp(42), dp(14), dp(42), dp(16));
        root.setBackground(new GradientDrawable(GradientDrawable.Orientation.TL_BR,
                new int[]{0xff11151c, 0xff08090b, 0xff0a0a0d}));
        LinearLayout header = brandBar(title);
        header.addView(new View(this), new LinearLayout.LayoutParams(0, 1, 1));
        header.addView(text(android.text.format.DateFormat.format("HH:mm", System.currentTimeMillis()).toString(), 22, Color.WHITE));
        root.addView(header, new LinearLayout.LayoutParams(-1, dp(62)));
    }
    private void objectRow(LinearLayout panel, String label, String subtitle, String kind, boolean online, Runnable action) {
        LinearLayout row = new LinearLayout(this);
        row.setGravity(Gravity.CENTER_VERTICAL); row.setPadding(dp(22),0,dp(22),0);
        row.setClickable(true); row.setFocusable(true); row.setTag(MOTION_CONTROL); row.setContentDescription(label);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, dp(78));
        lp.setMargins(dp(5), dp(5), dp(5), dp(5)); panel.addView(row, lp);
        TvIcon icon = new TvIcon(this, kind); row.addView(icon, new LinearLayout.LayoutParams(dp(29),dp(29)));
        LinearLayout names = new LinearLayout(this); names.setOrientation(LinearLayout.VERTICAL);
        names.setPadding(dp(19),0,dp(8),0); row.addView(names,new LinearLayout.LayoutParams(0,-2,1));
        TextView name = text(label,20,Color.WHITE); name.setSingleLine(true); name.setEllipsize(android.text.TextUtils.TruncateAt.END);
        name.setTypeface(Typeface.DEFAULT, Typeface.BOLD); names.addView(name);
        TextView detail = text(subtitle,15,0xffaeb2bc); detail.setSingleLine(true); detail.setEllipsize(android.text.TextUtils.TruncateAt.END);
        names.addView(detail);
        if ("sites".equals(kind)) row.addView(text(online ? "●  В сети    " : "●  Нет связи    ", 16, online ? 0xff40cf76 : 0xff9999a4));
        row.addView(text("›",33,0xffb0b4bf));
        row.setBackground(surface(0xff1d1e23,18,0));
        row.setOnFocusChangeListener((v, focused) -> {
            row.setBackground(surface(focused ? 0xff223859 : 0xff1d1e23,18, focused ? 0xff5b9aff : 0));
            icon.setSelected(focused); icon.invalidate(); detail.setTextColor(focused ? 0xffc7dcff : 0xffaeb2bc);
        });
        row.setOnClickListener(v -> action.run());
        if (!root.hasFocus()) row.requestFocus();
    }
    private void localWall() {
        hubSite = ""; hubName = ""; hubCatalog = null; selectedCam = null; touring = false; wall(0);
    }
    private void hubSitesScreen() {
        objectPage("Объекты"); touring = false; screenBack = this::localWall;
        int token = generation;
        LinearLayout panel = optionsPanel();
        objectRow(panel, "Этот сервер", "Камеры Viora Hub", "view", true, this::localWall);
        TextView loading = text("Загружаем объекты…", 19, 0xffaaaab3); panel.addView(loading);
        background(() -> { try {
            JSONObject fresh = request("GET", "/api/state", null);
            runOnUiThread(() -> {
                if (token != generation) return;
                if (!fresh.optBoolean("authed")) { cookie = ""; connect(); return; }
                state = fresh; panel.removeView(loading);
                JSONObject hub = fresh.optJSONObject("hub"); JSONArray sites = hub == null ? null : hub.optJSONArray("sites");
                if (sites == null || sites.length() == 0) panel.addView(text("Нет доступных объектов", 19, 0xffaaaab3));
                else for (int i = 0; i < sites.length() && i < 128; i++) {
                    JSONObject site = sites.optJSONObject(i); if (site == null) continue;
                    String id = site.optString("id"), name = site.optString("name", "Объект"); if (!HubPaths.site(id)) continue;
                    int writing = site.optInt("recording");
                    String subtitle = cameraCount(site.optInt("total")) + (writing > 0 ? "   ·   Идёт запись на " + writing : "");
                    objectRow(panel, name, subtitle, "sites", site.optBoolean("online"), () -> {
                        hubSite = id; hubName = name; hubCatalog = null; selectedCam = null; wallPage = 0; hubCameras();
                    });
                }
            });
        } catch (Exception e) { runOnUiThread(() -> { if (token == generation) { loading.setText("Не удалось загрузить объекты"); button(panel, "Повторить", this::hubSitesScreen); } }); } });
    }
    private void scheduleHubRefresh(String site, TextView counter, int token) {
        handler.postDelayed(() -> {
            if (token != generation || statusJobs.isShutdown()) return;
            statusJobs.execute(() -> {
                try {
                    JSONObject fresh = request("GET", "/api/hub/sites/" + site, null);
                    runOnUiThread(() -> {
                        if (token != generation || !site.equals(hubSite)) return;
                        JSONArray cams = fresh.optJSONArray("cameras"), before = hubCatalog.optJSONArray("cameras");
                        if (!site.equals(fresh.optString("id")) || !fresh.optBoolean("online") || cams == null) { hubCameras(); return; }
                        boolean changed = before == null || cams.length() != before.length() || !hubName.equals(fresh.optString("name"));
                        int online = 0;
                        for (int i = 0; i < cams.length(); i++) {
                            JSONObject cam = cams.optJSONObject(i), old = before == null ? null : before.optJSONObject(i);
                            if (cam == null || old == null || !cam.optString("id").equals(old.optString("id"))
                                    || !cam.optString("name").equals(old.optString("name"))
                                    || hubRight(cam, "archive") != hubRight(old, "archive")) { changed = true; break; }
                            if (cam.optBoolean("online")) online++;
                        }
                        if (changed) { hubCameras(); return; }
                        hubCatalog = fresh;
                        counter.setText("  " + online + " из " + cams.length() + " в сети");
                        scheduleHubRefresh(site, counter, token);
                    });
                } catch (Exception e) { runOnUiThread(() -> { if (token == generation) hubCameras(); }); }
            });
        }, 20000);
    }
    private void hubCameras() {
        final String site = hubSite;
        if (!HubPaths.site(site)) { hubSitesScreen(); return; }
        objectPage(hubName); screenBack = this::hubSitesScreen; int token = generation;
        LinearLayout panel = optionsPanel();
        TextView loading = text("Загружаем камеры…", 19, 0xffaaaab3); panel.addView(loading);
        background(() -> { try {
            JSONObject result = request("GET", "/api/hub/sites/" + site, null);
            if (!site.equals(result.optString("id"))) throw new Exception();
            runOnUiThread(() -> {
                if (token != generation || !site.equals(hubSite)) return;
                JSONArray cameras = result.optJSONArray("cameras");
                if (result.optBoolean("online") && cameras != null && cameras.length() > 0) {
                    hubCatalog = result; hubName = result.optString("name", hubName); wall(wallPage); return;
                }
                loading.setText(result.optBoolean("online") ? "Нет доступных камер" : "Нет связи с объектом");
                objectRow(panel,"Повторить","Проверить связь с объектом","wifi",true,this::hubCameras);
                objectRow(panel,"Другой объект","Открыть список","back",true,this::hubSitesScreen);
            });
        } catch (Exception e) { runOnUiThread(() -> {
            if (token == generation) {
                hubCatalog = null; loading.setText("Объект недоступен или доступ отозван");
                objectRow(panel,"Повторить","Проверить связь с объектом","wifi",true,this::hubCameras);
                objectRow(panel,"Другой объект","Открыть список","back",true,this::hubSitesScreen);
            }
        }); } });
    }
    private void hubCamera(JSONObject cam) {
        selectedCam = cam; objectPage(hubName); screenBack = () -> wall(wallPage);
        LinearLayout panel = optionsPanel();
        if (hubRight(cam, "view")) objectRow(panel, cameraTitle(cam), "Прямой эфир", "play", true, () -> hubLive(cam));
        if (hubRight(cam, "archive")) {
            objectRow(panel, "Архив Viora", "Записи и события по времени", "archive", true, () -> days(cam));
            addNvrAction(panel, cam, generation);
        }
        objectRow(panel, "Камеры", "Вернуться к видеостене", "grid", true, screenBack);
    }
    private void hubLive(JSONObject cam) {
        final String site = hubSite, id = cam.optString("id");
        if (!HubPaths.site(site) || !HubPaths.camera(id) || !hubRight(cam, "view")) return;
        selectedCam = cam; page("Подключение к камере…"); immersive(); screenBack = () -> wall(wallPage); int token = generation;
        final String stop = "/api/hub/sites/" + site + "/cameras/" + id + "/live/stop";
        background(() -> { try {
            JSONObject r = request("POST", "/api/hub/sites/" + site + "/cameras/" + id + "/live", new JSONObject().put("quality", "main"));
            String path = r.getString("url");
            if (!HubPaths.live(site, id, path)) { stopHubLive(stop); throw new Exception("Неверный адрес потока"); }
            runOnUiThread(() -> {
                if (token != generation || !site.equals(hubSite)) { stopHubLive(stop); return; }
                liveId = id; hubLiveStop = stop; play(base + path, () -> wall(wallPage), () -> hubLive(cam));
            });
        } catch (Exception e) { runOnUiThread(() -> { if (token == generation) { page("Поток недоступен"); immersive(); button(root, "Повторить", () -> hubLive(cam)); button(root, "Назад", () -> hubCamera(cam)); } }); } });
    }
    private void stopHubLive(String path) {
        final String origin = base, session = cookie;
        background(() -> {
            HttpURLConnection connection = null;
            try {
                connection = (HttpURLConnection)new URL(origin + path).openConnection();
                connection.setInstanceFollowRedirects(false); connection.setConnectTimeout(5000); connection.setReadTimeout(5000);
                connection.setRequestMethod("POST"); connection.setRequestProperty("Cookie", session);
                connection.setDoOutput(true); connection.setRequestProperty("Content-Type", "application/json");
                connection.getOutputStream().write("{}".getBytes(StandardCharsets.UTF_8)); connection.getResponseCode();
            } catch (Exception ignored) { } finally { if (connection != null) connection.disconnect(); }
        });
    }
    private void live(JSONObject cam) { live(cam, () -> cameraMenu(cam)); }
    private void live(JSONObject cam, Runnable back) { selectedCam = cam; page("Подключение к камере…"); screenBack = back; String id = cam.optString("id"); int page = generation; background(() -> { JSONObject r = request("POST", "/api/cameras/" + id + "/live", new JSONObject()); String path = r.getString("url"); if (!path.matches("/live/[0-9a-f]{8}(-s)?/index\\.m3u8")) throw new Exception("Неверный адрес потока"); runOnUiThread(() -> { if (page != generation) { stopLive(id); return; } liveId = id; play(base + path, back, () -> live(cam, back)); }); }); }
    private void eventsScreen() {
        final String site = hubSite;
        final JSONObject focus = selectedCam;
        final boolean remote = !site.isEmpty();
        if (remote && (!HubPaths.site(site) || focus == null || !HubPaths.camera(focus.optString("id")))) return;
        final String endpoint = remote ? "/api/hub/sites/" + site + "/events/" + focus.optString("id") : "/api/events?limit=100";
        page(remote ? "События · " + cameraTitle(focus) : "События"); immersive(); screenBack = () -> wall(wallPage); int token = generation;
        TextView loading = text("Загружаем события…", 19, 0xffaaaab3); root.addView(loading);
        background(() -> { try {
            JSONArray events = request("GET", endpoint, null).optJSONArray("events");
            runOnUiThread(() -> { if (token != generation) return; root.removeView(loading); ScrollView scroll = new ScrollView(this); root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1)); LinearLayout list = new LinearLayout(this); list.setOrientation(LinearLayout.VERTICAL); scroll.addView(list);
                if (events == null || events.length() == 0) list.addView(text("Событий пока нет",20,0xffaaaab3));
                else for (int i=0;i<events.length();i++) { JSONObject ev=events.optJSONObject(i); if(ev==null) continue; String id=ev.optString("cam"), kind=ev.optString("kind"); JSONObject cam = remote ? focus : cameraById(id); String label = remote ? ev.optString("label", "Событие") : "motion".equals(kind) ? eventKind(ev) : "offline".equals(kind) ? "Нет связи" : "online".equals(kind) ? "На связи" : kind; double time=ev.optDouble("t",0); String when=new SimpleDateFormat("dd.MM HH:mm:ss",Locale.getDefault()).format(new Date((long)(time*1000))); button(list,when+"   ·   "+label+"   ·   "+(cam==null ? "Система" : cameraTitle(cam)), () -> { if(cam != null && (remote ? hubRight(cam, "archive") : right(cam,"archive"))) archiveRequest(cam,null,Math.max(0,time-3)); else message("Нет доступа к архиву этого события"); }); }
                button(list,"Назад",() -> wall(wallPage));
            });
        } catch(Exception e) { runOnUiThread(() -> { if(token==generation) { loading.setText("Не удалось загрузить события"); button(root,"Повторить",this::eventsScreen); button(root,"Назад",() -> wall(wallPage)); } }); } });
    }
    private JSONObject cameraById(String id) { JSONArray a=state.optJSONArray("cameras"); if(a!=null)for(int i=0;i<a.length();i++){JSONObject c=a.optJSONObject(i);if(c!=null&&id.equals(c.optString("id")))return c;}return null; }
    private void days(JSONObject cam) { archiveRequest(cam,null,-1); }
    private void archiveRequest(JSONObject cam, String chosen, double target) {
        selectedCam = cam; page("Архив · загрузка…"); immersive(); screenBack = () -> wall(wallPage); int token=generation; String cid=cam.optString("id");
        final String site = hubSite;
        if (!HubPaths.camera(cid) || (!site.isEmpty() && (!HubPaths.site(site) || !hubRight(cam, "archive")))) { wall(wallPage); return; }
        final String archiveBase = (site.isEmpty() ? "/api/" : "/api/hub/sites/" + site + "/") + "archive/" + cid;
        background(() -> { try {
            JSONArray days=request("GET",archiveBase+"/days",null).optJSONArray("days");
            if(days==null) days=new JSONArray(); String day=chosen;
            if(day==null && target>0) day=new SimpleDateFormat("yyyy-MM-dd",Locale.US).format(new Date((long)(target*1000)));
            if(day==null && days.length()>0) day=days.optString(days.length()-1);
            if(day==null || !day.matches("[0-9]{4}-[0-9]{2}-[0-9]{2}")) { JSONArray finalDays=days; runOnUiThread(() -> { if(token==generation) archiveEmpty(cam,finalDays); }); return; }
            JSONObject data=request("GET",archiveBase+"?day="+day,null);
            if (chosen == null && target > 0 && data.has("start") && data.has("end")) {
                int adjustment = target < data.optDouble("start") ? -1 : target >= data.optDouble("end") ? 1 : 0;
                if (adjustment != 0) { String adjacent = LocalDate.parse(day).plusDays(adjustment).toString(); for(int i=0;i<days.length();i++) if(adjacent.equals(days.optString(i))) { day=adjacent; data=request("GET",archiveBase+"?day="+day,null); break; } }
            }
            JSONArray finalDays=days; String finalDay=day; JSONObject finalData=data;
            runOnUiThread(() -> { if(token==generation) archiveView(cam,finalDays,finalDay,finalData,target); });
        } catch(Exception e){runOnUiThread(() -> { if(token==generation){page("Архив недоступен");immersive();button(root,"Повторить",() -> archiveRequest(cam,chosen,target));button(root,"Назад",() -> wall(wallPage));}});} });
    }
    private void archiveEmpty(JSONObject cam, JSONArray days) {
        objectPage("Архив · " + cameraTitle(cam)); screenBack=() -> wall(wallPage);
        LinearLayout list = optionsPanel();
        list.addView(text("В архиве Viora пока нет записей", 21, 0xffb5b5bf));
        addNvrAction(list, cam, generation);
        objectRow(list, "Назад", "Вернуться к камерам", "back", true, screenBack);
    }
    private void addNvrAction(LinearLayout container, JSONObject cam, int token) {
        final String site = hubSite, endpoint = HubPaths.nvr(site, cam.optString("id"));
        if (endpoint == null || !(site.isEmpty() ? right(cam, "archive") : hubRight(cam, "archive"))) return;
        background(() -> {
            try {
                JSONObject cap = request("GET", endpoint, null);
                if (cap.optBoolean("supported")) runOnUiThread(() -> {
                    if (token != generation || !site.equals(hubSite)) return;
                    String label = container == root || container.getOrientation() == LinearLayout.VERTICAL ? "Архив регистратора" : "Регистратор";
                    if (container != root && container.getOrientation() == LinearLayout.VERTICAL)
                        objectRow(container, label, "Выбрать дату и время", "archive", true, () -> nvrScreen(cam, cap));
                    else button(container, label, () -> nvrScreen(cam, cap));
                });
            } catch (Exception ignored) { }
        });
    }
    private void archiveChooseDay(JSONObject cam, JSONArray days, String selected) {
        page("Дата записи"); immersive(); screenBack=() -> archiveRequest(cam,selected,archiveTime);
        ScrollView scroll=new ScrollView(this);root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));LinearLayout list=new LinearLayout(this);list.setOrientation(LinearLayout.VERTICAL);scroll.addView(list);
        for(int i=days.length()-1;i>=0;i--){String day=days.optString(i);if(day.matches("[0-9]{4}-[0-9]{2}-[0-9]{2}"))button(list,day,() -> archiveRequest(cam,day,-1));}
        button(list,"Назад",() -> archiveRequest(cam,selected,archiveTime));
    }
    private void archiveView(JSONObject cam, JSONArray days, String day, JSONObject data, double target) {
        page("");root.removeAllViews();root.setPadding(0,0,0,0);root.setBackgroundColor(Color.BLACK);immersive();awake(true);
        screenBack=() -> wall(wallPage); resumePlayback=() -> archiveRequest(cam,day,archiveTime); int token=generation;
        archiveDay=day; archiveSegments=data.optJSONArray("segments");if(archiveSegments==null)archiveSegments=new JSONArray();JSONArray events=data.optJSONArray("events");if(events==null)events=new JSONArray();
        archiveIndex=-1;archivePrepared=false;archiveMedia=null;archiveClip=false;archiveClipLoading=false;
        double initial=target; if(initial<0&&archiveSegments.length()>0){JSONObject last=archiveSegments.optJSONObject(archiveSegments.length()-1);initial=last==null?0:Math.max(last.optDouble("start"),last.optDouble("end")-15);}
        if(initial<=0)initial=data.optDouble("start",System.currentTimeMillis()/1000d); archiveTime=initial;
        FrameLayout stage=new FrameLayout(this);root.addView(stage,new LinearLayout.LayoutParams(-1,-1));
        video=new VideoView(this);stage.addView(video,new FrameLayout.LayoutParams(-1,-1));
        if(archiveSegments.length()==0) { TextView noVideo=text("За этот день записей нет",22,0xffc7c7cf);noVideo.setGravity(Gravity.CENTER);stage.addView(noVideo,new FrameLayout.LayoutParams(-1,-1)); }
        LinearLayout top=new LinearLayout(this);top.setGravity(Gravity.CENTER_VERTICAL);top.setPadding(dp(40),dp(20),dp(40),dp(8));top.setBackgroundColor(0x99000000);stage.addView(top,new FrameLayout.LayoutParams(-1,dp(75),Gravity.TOP));
        Button back=button(top,"‹",() -> wall(wallPage));back.setTextSize(25); TextView heading=text("  "+cameraTitle(cam)+"   │   Архив",23,Color.WHITE);heading.setTypeface(Typeface.DEFAULT,Typeface.BOLD);top.addView(heading); View topSpace=new View(this);top.addView(topSpace,new LinearLayout.LayoutParams(0,1,1)); JSONObject settings=hubSite.isEmpty() ? state.optJSONObject("settings") : null;String arm=settings==null?"":settings.optString("arm","");String guard="away".equals(arm)?"Охрана":"home".equals(arm)?"Дома":"off".equals(arm)?"Снято":"";if(!guard.isEmpty()){TvIcon shield=new TvIcon(this,"shield");top.addView(shield,new LinearLayout.LayoutParams(dp(19),dp(19)));top.addView(text("  "+guard+"    │    ",16,Color.WHITE));}top.addView(text(android.text.format.DateFormat.format("HH:mm",System.currentTimeMillis()).toString(),22,Color.WHITE));
        LinearLayout bottom=new LinearLayout(this);bottom.setOrientation(LinearLayout.VERTICAL);bottom.setPadding(dp(28),dp(15),dp(28),dp(16));bottom.setBackground(surface(0xe6202025,26,0xff48484d));FrameLayout.LayoutParams bp=new FrameLayout.LayoutParams(-1,dp(180),Gravity.BOTTOM);bp.setMargins(dp(36),0,dp(36),dp(22));stage.addView(bottom,bp);
        archiveClock=text("",31,Color.WHITE);archiveClock.setTypeface(Typeface.DEFAULT,Typeface.BOLD);FrameLayout.LayoutParams cp=new FrameLayout.LayoutParams(-2,-2,Gravity.BOTTOM|Gravity.START);cp.setMargins(dp(48),0,0,dp(212));stage.addView(archiveClock,cp);
        archiveTimeline=new ArchiveTimeline(this,archiveSegments,events,archiveTime,t -> archiveSeek(cam,t,token));bottom.addView(archiveTimeline,new LinearLayout.LayoutParams(-1,dp(76)));
        LinearLayout controls=new LinearLayout(this);controls.setGravity(Gravity.CENTER_VERTICAL);bottom.addView(controls,new LinearLayout.LayoutParams(-1,0,1));
        button(controls,"▣  "+day,() -> archiveChooseDay(cam,days,day));View space=new View(this);controls.addView(space,new LinearLayout.LayoutParams(0,1,1));
        button(controls,"↶ 15",() -> archiveSeek(cam,archiveTime-15,token)); Button toggle=button(controls,"Ⅱ",() -> {});toggle.setOnClickListener(v -> {if(video!=null){if(video.isPlaying()){video.pause();toggle.setText("▶");}else{video.start();toggle.setText("Ⅱ");}}});toggle.setTextSize(23);
        button(controls,"15 ↷",() -> archiveSeek(cam,archiveTime+15,token));View space2=new View(this);controls.addView(space2,new LinearLayout.LayoutParams(0,1,1));
        addNvrAction(controls,cam,token);
        Button sound=button(controls,archiveMuted?"Звук выкл.":"Звук вкл.",() -> {});sound.setOnClickListener(v -> {archiveMuted=!archiveMuted;sound.setText(archiveMuted?"Звук выкл.":"Звук вкл.");if(archiveMedia!=null)try{archiveMedia.setVolume(archiveMuted?0:1,archiveMuted?0:1);}catch(IllegalStateException ignored){} });
        Button speed=button(controls,formatSpeed(),() -> {});speed.setOnClickListener(v -> {archiveSpeed=archiveSpeed==1f?1.5f:archiveSpeed==1.5f?2f:1f;speed.setText(formatSpeed());applyArchiveSpeed();});
        if (hubSite.isEmpty()) {
            if (right(cam,"view")) button(controls,"▶  В эфир",() -> live(cam,() -> archiveRequest(cam,day,archiveTime)));
        } else if (hubRight(cam, "view")) button(controls,"▶  В эфир",() -> hubLive(cam));
        video.setOnPreparedListener(mp -> {
            if(token!=generation)return;
            int duration=mp.getDuration();
            if(duration<=0) {
                archivePrepared=false;
                if(hubSite.isEmpty() && !archiveClip && archiveIndex>=0) { JSONObject part=archiveSegments.optJSONObject(archiveIndex); if(part!=null) { deferArchiveClip(cam,part,archiveTime,token); return; } }
                message("Этот фрагмент не поддерживает перемотку"); return;
            }
            archiveMedia=mp;archivePrepared=true;archiveClipLoading=false;mp.setVolume(archiveMuted?0:1,archiveMuted?0:1);
            archiveOffset=Math.min(archiveOffset,Math.max(0,duration-1000)); archiveTime=archiveSourceStart+archiveOffset/1000d;
            if(archiveOffset>0)video.seekTo(archiveOffset);video.start();applyArchiveSpeed();
        });
        video.setOnCompletionListener(mp -> {
            if(token!=generation||archiveIndex<0)return;JSONObject current=archiveSegments.optJSONObject(archiveIndex);
            if(archiveClip && current!=null && current.optDouble("end")-archiveSourceEnd>=1) { deferArchiveClip(cam,current,archiveSourceEnd+.1,token); return; }
            if(archiveIndex+1<archiveSegments.length()){JSONObject next=archiveSegments.optJSONObject(archiveIndex+1);if(next!=null)archiveSeek(cam,next.optDouble("start"),token);}
        });
        video.setOnErrorListener((mp,what,extra) -> {if(token==generation){JSONObject current=archiveIndex>=0?archiveSegments.optJSONObject(archiveIndex):null;if(hubSite.isEmpty()&&!archiveClip&&current!=null)deferArchiveClip(cam,current,archiveTime,token);else message("Не удалось воспроизвести запись");}return true;});
        edgeChrome=true;wallHeader=top;wallDock=bottom;wallFirst=archiveTimeline; showChrome();
        archiveTimeline.requestFocus(); archiveSeek(cam,archiveTime,token); updateArchiveClock(token);
    }
    private String formatSpeed() { return archiveSpeed == 1f ? "1×" : archiveSpeed == 1.5f ? "1,5×" : "2×"; }
    private void applyArchiveSpeed() { if (archiveMedia != null) try { archiveMedia.setPlaybackParams(archiveMedia.getPlaybackParams().setSpeed(archiveSpeed)); } catch (IllegalArgumentException | IllegalStateException ignored) { } }
    private void updateArchiveClock(int token) {
        if(token!=generation||archiveClock==null)return;
        if(archivePrepared && video!=null && archiveIndex>=0 && video.isPlaying()) {archiveTime=archiveSourceStart+video.getCurrentPosition()/1000d;}
        archiveClock.setText(new SimpleDateFormat("HH:mm:ss  ·  dd MMMM",new Locale("ru")).format(new Date((long)(archiveTime*1000)))); if(archiveTimeline!=null)archiveTimeline.position(archiveTime);
        handler.postDelayed(() -> updateArchiveClock(token),500);
    }
    private void archiveSeek(JSONObject cam, double requested, int token) {
        if(token!=generation||archiveSegments==null||archiveSegments.length()==0)return;
        double[] starts=new double[archiveSegments.length()], ends=new double[archiveSegments.length()];
        for(int i=0;i<archiveSegments.length();i++){JSONObject part=archiveSegments.optJSONObject(i);starts[i]=part==null?Double.NaN:part.optDouble("start",Double.NaN);ends[i]=part==null?Double.NaN:part.optDouble("end",Double.NaN);}
        ArchivePosition position=ArchivePosition.find(starts,ends,requested,requested<archiveTime); if(position==null)return; int found=position.index; double time=position.time;
        JSONObject seg=archiveSegments.optJSONObject(found);if(seg==null)return;String source;
        if (hubSite.isEmpty()) {
            String file = seg.optString("file"); if (!file.matches("[A-Za-z0-9_./-]+") || file.contains("..")) return;
            source = "/rec/" + file + "?fast=1";
        } else {
            source = seg.optString("url");
            if (!HubPaths.recording(hubSite, cam.optString("id"), archiveDay, source)) return;
        }
        archiveTime=time;
        if(found==archiveIndex && archiveClip && archiveClipLoading && time>=archiveSourceStart && time<archiveSourceEnd) { archiveOffset=(int)Math.max(0,(time-archiveSourceStart)*1000); if(archiveTimeline!=null)archiveTimeline.position(archiveTime); return; }
        if(found==archiveIndex && archivePrepared && time>=archiveSourceStart && time<archiveSourceEnd) {
            int duration=video.getDuration(); if(duration>0){archiveOffset=(int)Math.max(0,Math.min(Math.max(0,duration-1000),(time-archiveSourceStart)*1000));archiveTime=archiveSourceStart+archiveOffset/1000d;video.seekTo(archiveOffset);if(!video.isPlaying())video.start();}
        } else if(found==archiveIndex && archiveClip) {
            loadArchiveClip(cam,seg,time,token);
        } else {
            archiveSerial++; archiveIndex=found;archivePrepared=false;archiveClip=false;archiveClipLoading=false;archiveSourceStart=seg.optDouble("start");archiveSourceEnd=seg.optDouble("end");archiveOffset=(int)Math.max(0,Math.min(Integer.MAX_VALUE,(time-archiveSourceStart)*1000));
            Map<String,String> headers=new HashMap<>();headers.put("Cookie",cookie);video.setVideoURI(Uri.parse(base + source),headers);
        }
        if(archiveTimeline!=null)archiveTimeline.position(archiveTime);
    }
    private void deferArchiveClip(JSONObject cam, JSONObject segment, double wanted, int token) {
        final VideoView current=video;final int serial=archiveSerial,index=archiveIndex;
        if(current!=null)current.post(() -> {if(token==generation&&serial==archiveSerial&&video==current&&index==archiveIndex)loadArchiveClip(cam,segment,wanted,token);});
    }
    private void loadArchiveClip(JSONObject cam, JSONObject segment, double wanted, int token) {
        if (!hubSite.isEmpty()) return;
        ArchiveClipPlan plan=ArchiveClipPlan.make(segment.optDouble("start",Double.NaN),segment.optDouble("end",Double.NaN),wanted);
        if(plan==null){message("Не удалось подготовить запись для перемотки");return;}
        final int serial=++archiveSerial; final String cid=cam.optString("id"), origin=base, session=cookie;
        if(!cid.matches("[0-9a-f]{8}"))return;
        archiveClip=true;archiveClipLoading=true;archiveSourceStart=plan.from;archiveSourceEnd=plan.to;archiveTime=plan.position;archiveOffset=(int)Math.max(0,(plan.position-plan.from)*1000);video.stopPlayback();
        archiveJobs.execute(() -> {
            File tmp=new File(getCacheDir(),"archive-temp-"+token+"-"+serial+".mp4");HttpURLConnection connection=null;
            try {
                connection=(HttpURLConnection)new URL(origin+"/api/archive/"+cid+"/clip?from="+plan.from+"&to="+plan.to).openConnection();
                connection.setInstanceFollowRedirects(false);connection.setConnectTimeout(10000);connection.setReadTimeout(120000);connection.setRequestProperty("Cookie",session);
                if(connection.getResponseCode()!=200)throw new Exception("Сервер не смог подготовить запись");
                long size=0;try(InputStream in=connection.getInputStream();FileOutputStream out=new FileOutputStream(tmp)){byte[] buf=new byte[32768];int n;while((n=in.read(buf))!=-1){if(token!=generation||serial!=archiveSerial)throw new Exception("Отменено");size+=n;if(size>128_000_000)throw new Exception("Фрагмент слишком большой");out.write(buf,0,n);}}
                if(size<1024)throw new Exception("Сервер вернул пустой фрагмент");
                runOnUiThread(() -> { if(token!=generation||serial!=archiveSerial){tmp.delete();return;} if(archiveClipFile!=null&&!archiveClipFile.equals(tmp))archiveClipFile.delete();archiveClipFile=tmp;archiveClipLoading=false;video.setVideoPath(tmp.getAbsolutePath()); });
            } catch(Exception e) {tmp.delete();runOnUiThread(() -> {if(token==generation&&serial==archiveSerial){archiveClipLoading=false;message(e.getMessage()==null?"Не удалось подготовить запись":e.getMessage());}});}
            finally {if(connection!=null)connection.disconnect();}
        });
    }
    private void play(String url, Runnable back, Runnable resume) {
        resumePlayback = resume; playerBack = back;
        root.removeAllViews(); root.setPadding(0,0,0,0); root.setBackgroundColor(Color.BLACK); immersive(); awake(true); edgeChrome = true;
        FrameLayout stage = new FrameLayout(this); root.addView(stage,new LinearLayout.LayoutParams(-1,-1));
        video = new VideoView(this); stage.addView(video,new FrameLayout.LayoutParams(-1,-1));
        LinearLayout top = new LinearLayout(this); top.setPadding(dp(35),dp(16),dp(35),dp(8)); top.setGravity(Gravity.CENTER_VERTICAL); top.setBackgroundColor(0x88000000); stage.addView(top,new FrameLayout.LayoutParams(-1,dp(72),Gravity.TOP));
        Button close=button(top,"‹",back); close.setTextSize(25); TextView name=text("   "+(selectedCam == null ? "Viora" : cameraTitle(selectedCam)),23,Color.WHITE);name.setTypeface(Typeface.DEFAULT,Typeface.BOLD);top.addView(name); if(liveId!=null)top.addView(text("   ●  Эфир",17,0xffff6259));
        LinearLayout holder = new LinearLayout(this); holder.setGravity(Gravity.CENTER); FrameLayout.LayoutParams foot=new FrameLayout.LayoutParams(-1,dp(88),Gravity.BOTTOM);foot.bottomMargin=dp(12);stage.addView(holder,foot);
        LinearLayout controls = new LinearLayout(this);controls.setPadding(dp(8),dp(5),dp(8),dp(5));controls.setGravity(Gravity.CENTER);controls.setBackground(surface(0xee1d1d21,40,0xff48484d));holder.addView(controls);
        dockButton(controls,"back","Назад",back);
        if(liveId==null)dockButton(controls,"rewind","−15 сек",() -> {if(video!=null)video.seekTo(Math.max(0,video.getCurrentPosition()-15000));});
        final LinearLayout[] pauseItem=new LinearLayout[1];pauseItem[0]=dockButton(controls,"pause","Пауза",() -> {if(video!=null){if(video.isPlaying()){video.pause();((TextView)pauseItem[0].getChildAt(1)).setText("Продолжить");}else{video.start();((TextView)pauseItem[0].getChildAt(1)).setText("Пауза");}}});
        if(liveId==null)dockButton(controls,"forward","+15 сек",() -> {if(video!=null)video.seekTo(Math.min(video.getDuration(),video.getCurrentPosition()+15000));});
        final LinearLayout[] soundItem=new LinearLayout[1]; soundItem[0]=dockButton(controls,"sound",fullMuted?"Звук":"Звук вкл.",() -> {fullMuted=!fullMuted; if(fullMedia!=null)try{fullMedia.setVolume(fullMuted?0:1,fullMuted?0:1);}catch(IllegalStateException ignored){} ((TextView)soundItem[0].getChildAt(1)).setText(fullMuted?"Звук":"Звук вкл.");});
        if(liveId!=null && selectedCam!=null && (hubSite.isEmpty() ? right(selectedCam,"archive") : hubRight(selectedCam,"archive")))dockButton(controls,"archive","Архив",() -> days(selectedCam));
        wallHeader=top;wallDock=holder;wallFirst=close;showChrome();
        Map<String,String> headers=new HashMap<>();headers.put("Cookie",cookie);final VideoView player=video;final int token=generation;final int[] retries={0};
        player.setOnPreparedListener(mp -> {fullMedia=mp;mp.setVolume(fullMuted?0:1,fullMuted?0:1);retries[0]=0;mp.start();});
        player.setOnErrorListener((mp,what,extra) -> {if(++retries[0]>6){message("Видео недоступно. Вернитесь и повторите попытку.");return true;}handler.postDelayed(() -> {if(token==generation&&video==player){player.setVideoURI(Uri.parse(url),headers);player.start();}},3000);return true;});
        player.setVideoURI(Uri.parse(url),headers); close.requestFocus();
    }
    private void stopLive(String id) { background(() -> { try { request("POST", "/api/cameras/" + id + "/live/stop", new JSONObject()); } catch (Exception ignored) { } }); }
    private void stopVideo() { archiveSerial++; archiveClipLoading=false; if(archiveClipFile!=null){archiveClipFile.delete();archiveClipFile=null;} fullMedia = null; archivePrepared = false; archiveMedia = null; archiveTimeline = null; archiveClock = null; wallMedia.clear(); for (WallVideo p : wallPlayers) p.stop(); wallPlayers.clear(); for (String id : wallIds) stopLive(id); wallIds.clear(); for (String stop : wallHubStops) stopHubLive(stop); wallHubStops.clear(); if (video != null) { video.stopPlayback(); video = null; } if (liveId != null) { String id = liveId; String path = hubLiveStop; liveId = null; hubLiveStop = null; if (path == null) stopLive(id); else stopHubLive(path); } }
    @Override public void onBackPressed() { if (playerBack != null) { Runnable action = playerBack; playerBack = null; action.run(); } else if (screenBack != null) { Runnable action = screenBack; screenBack = null; action.run(); } else if (state != null) wall(wallPage); else connect(); }
    @Override protected void onDestroy() { handler.removeCallbacksAndMessages(null); images.shutdownNow(); archiveJobs.shutdownNow(); statusJobs.shutdownNow(); queue.shutdown(); super.onDestroy(); }
    @Override protected void onStop() { super.onStop(); stopTourTimer(); awake(false); pendingResume = resumePlayback != null ? resumePlayback : nvrFlow ? (playerBack != null ? playerBack : screenBack) : null; resumePlayback = null; generation++; cancelNvr(); stopVideo(); }
    @Override protected void onResume() { super.onResume(); if (pendingResume != null) { Runnable action = pendingResume; pendingResume = null; action.run(); } }
    private HttpURLConnection github(String address) throws Exception {
        URL url = new URL(address);
        for (int i = 0; i < 6; i++) {
            if (!"https".equalsIgnoreCase(url.getProtocol())) throw new Exception("Обновление требует HTTPS");
            HttpURLConnection c = (HttpURLConnection)url.openConnection(); c.setInstanceFollowRedirects(false); c.setConnectTimeout(15000); c.setReadTimeout(30000); c.setRequestProperty("User-Agent", "Viora-TV");
            int status = c.getResponseCode(); if (status >= 300 && status < 400) { String location = c.getHeaderField("Location"); c.disconnect(); if (location == null) throw new Exception("Пустой адрес перенаправления"); url = new URL(url, location); continue; }
            if (status != 200) { c.disconnect(); throw new Exception("GitHub: HTTP " + status); } return c;
        } throw new Exception("Слишком много перенаправлений");
    }
    private void checkUpdate() {
        background(() -> {
            HttpURLConnection c = github("https://api.github.com/repos/mikolord/rack-rec/releases/latest"); ByteArrayOutputStream data = new ByteArrayOutputStream(); byte[] b = new byte[8192]; int n; InputStream in = c.getInputStream(); while ((n = in.read(b)) != -1) { data.write(b, 0, n); if (data.size() > 2_000_000) throw new Exception("Слишком большой ответ GitHub"); } c.disconnect();
            JSONObject release = new JSONObject(data.toString("UTF-8"));
            String tag = release.getString("tag_name");
            String installed = getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
            if (new SemVer(tag).compareTo(new SemVer(installed)) <= 0) { runOnUiThread(() -> message("Установлена последняя версия")); return; }
            JSONArray assets = release.getJSONArray("assets"); String address = null; for (int i = 0; i < assets.length(); i++) { JSONObject asset = assets.getJSONObject(i); if ("viora-tv.apk".equals(asset.optString("name"))) address = asset.optString("browser_download_url"); }
            if (address == null || !address.startsWith("https://github.com/mikolord/rack-rec/releases/download/")) throw new Exception("В последнем выпуске нет viora-tv.apk");
            final String download = address; runOnUiThread(() -> dialog("Доступна версия " + tag + ". Скачать обновление Viora TV?", "Скачать", () -> background(() -> downloadUpdate(download))));
        });
    }
    @SuppressWarnings("deprecation") private void downloadUpdate(String address) throws Exception {
        File target = new File(getCacheDir(), "update.apk"); File tmp = new File(getCacheDir(), "update-temp.apk"); HttpURLConnection c = github(address); long size = 0; try (InputStream in = c.getInputStream(); FileOutputStream out = new FileOutputStream(tmp)) { byte[] b = new byte[32768]; int n; while ((n = in.read(b)) != -1) { size += n; if (size > 100_000_000) throw new Exception("Слишком большой APK"); out.write(b, 0, n); } } catch(Exception e) { tmp.delete(); throw e; } finally { c.disconnect(); }
        PackageManager pm = getPackageManager(); PackageInfo installed = pm.getPackageInfo(getPackageName(), PackageManager.GET_SIGNATURES); PackageInfo candidate = pm.getPackageArchiveInfo(tmp.getAbsolutePath(), PackageManager.GET_SIGNATURES);
        if (candidate == null || !getPackageName().equals(candidate.packageName) || candidate.versionCode <= installed.versionCode || candidate.signatures == null || installed.signatures == null || candidate.signatures.length != 1 || installed.signatures.length != 1 || !Arrays.equals(candidate.signatures[0].toByteArray(), installed.signatures[0].toByteArray())) { tmp.delete(); throw new Exception("APK не прошёл проверку имени, версии или подписи"); }
        if (target.exists() && !target.delete()) throw new Exception("Не удалось заменить скачанный файл"); if (!tmp.renameTo(target)) throw new Exception("Не удалось сохранить APK");
        runOnUiThread(() -> { Intent intent = new Intent(Intent.ACTION_VIEW); intent.setDataAndType(Uri.parse("content://org.viora.tv.apk/update.apk"), "application/vnd.android.package-archive"); intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION); try { startActivity(intent); } catch (Exception e) { message("Не удалось открыть установщик: " + e.getMessage()); } });
    }
}
