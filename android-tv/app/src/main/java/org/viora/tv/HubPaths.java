package org.viora.tv;

/** Validate media paths before attaching the authenticated Hub session. */
final class HubPaths {
    private HubPaths() { }
    static boolean site(String id) { return id != null && id.matches("[0-9a-f]{16}"); }
    static boolean camera(String id) { return id != null && id.matches("[0-9a-f]{8}"); }
    static String nvr(String site, String camera) {
        if (!camera(camera) || site == null || (!site.isEmpty() && !site(site))) return null;
        return (site.isEmpty() ? "/api/" : "/api/hub/sites/" + site + "/") + "archive/" + camera + "/nvr";
    }
    static boolean job(String id) { return id != null && id.matches("[0-9a-f]{24}"); }
    static boolean live(String site, String camera, String path) {
        return site(site) && camera(camera) && path != null &&
            path.matches("/api/hub/sites/" + site + "/cameras/" + camera + "/live/(main|sub)/index\\.m3u8");
    }
    static boolean recording(String site, String camera, String day, String path) {
        return site(site) && camera(camera) && day != null && day.matches("[0-9]{4}-[0-9]{2}-[0-9]{2}") && path != null &&
            path.matches("/api/hub/sites/" + site + "/archive/" + camera + "/" + day + "/(?:[01][0-9]|2[0-3])-[0-5][0-9]-[0-5][0-9]\\.mp4");
    }
}
