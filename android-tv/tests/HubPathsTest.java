package org.viora.tv;

public final class HubPathsTest {
    public static void main(String[] args) {
        String s = "1234567890abcdef", c = "12345678";
        String live = "/api/hub/sites/" + s + "/cameras/" + c + "/live/main/index.m3u8";
        String rec = "/api/hub/sites/" + s + "/archive/" + c + "/2026-12-31/12-34-56.mp4";
        if (!HubPaths.live(s, c, live) || !HubPaths.recording(s, c, "2026-12-31", rec)) throw new AssertionError("valid paths");
        if (HubPaths.live(s, c, "https://example.com" + live) || HubPaths.live(s, c, "//example.com" + live) ||
            HubPaths.live(s, c, live + "?redirect=1") || HubPaths.recording(s, c, "2026-12-31", rec + "?x=1") ||
            HubPaths.recording(s, c, "2026-12-31", rec.replace("12-34-56", "../private")) ||
            HubPaths.recording(s, "87654321", "2026-12-31", rec)) throw new AssertionError("unsafe paths");
        if (!("/api/hub/sites/" + s + "/archive/" + c + "/nvr").equals(HubPaths.nvr(s, c)) ||
            !("/api/archive/" + c + "/nvr").equals(HubPaths.nvr("", c)) ||
            HubPaths.nvr("../", c) != null || HubPaths.nvr(s, "../123456") != null ||
            !HubPaths.job(s + c) || HubPaths.job(s + "/" + c) || HubPaths.job(null)) throw new AssertionError("NVR paths");
        System.out.println("HubPaths OK");
    }
}
