mod bridge;
#[cfg(target_os = "linux")]
mod scanout;
use std::os::{fd::FromRawFd, unix::net::UnixStream};
use tauri::{webview::NewWindowResponse, Manager, WebviewWindowBuilder};

fn main() {
    #[cfg(target_os = "linux")]
    let buffer = scanout::buffer().expect("display buffer");
    // fd 0 is a socketpair owned by this launch. Do not leak either end
    // to auxiliary processes, or accept a network-backed input descriptor.
    let fd = unsafe { libc::fcntl(0, libc::F_DUPFD_CLOEXEC, 3) };
    if fd < 0 {
        std::process::exit(2);
    }
    let stream = unsafe { UnixStream::from_raw_fd(fd) };
    if stream.peer_addr().map_or(true, |a| !a.is_unnamed()) {
        std::process::exit(2);
    }
    unsafe {
        libc::fcntl(0, libc::F_SETFD, libc::FD_CLOEXEC);
    }
    tauri::Builder::default()
        .manage(bridge::Bridge::new(stream).expect("local connection"))
        .invoke_handler(tauri::generate_handler![bridge::rpc])
        .setup(move |app| {
            app.state::<bridge::Bridge>().listen(app.handle().clone())?;
            let config = &app.config().app.windows[0];
            let builder = WebviewWindowBuilder::from_config(app, config)?;
            #[cfg(target_os = "macos")]
            let builder = builder
                .decorations(false)
                .center()
                .title("暮光 · Mac 离线工作区");
            #[cfg(target_os = "macos")]
            let builder = if std::env::var_os("TWILIGHT_WEBVIEW_TEST").is_some() {
                builder.background_throttling(tauri::utils::config::BackgroundThrottlingPolicy::Disabled)
            } else {
                builder
            };
            let window = builder
                .on_navigation(|url| {
                    url.scheme() == "tauri"
                        && url.host_str() == Some("localhost")
                        && matches!(url.path(), "/" | "/index.html")
                })
                .on_new_window(|_, _| NewWindowResponse::Deny)
                .build()?;
            #[cfg(target_os = "linux")]
            let broker = app.state::<bridge::Bridge>().inner().clone();
            #[cfg(target_os = "linux")]
            window.with_webview(move |webview| {
                let view = webview.inner();
                scanout::attach(&view, buffer, broker).expect("display surface");
                use webkit2gtk::{HardwareAccelerationPolicy, SettingsExt, WebViewExt};
                if let Some(settings) = WebViewExt::settings(&view) {
                    settings.set_hardware_acceleration_policy(HardwareAccelerationPolicy::Always);
                    settings.set_enable_developer_extras(false);
                    settings.set_enable_media_stream(false);
                    settings.set_enable_webaudio(false);
                    settings.set_enable_html5_local_storage(false);
                    settings.set_enable_write_console_messages_to_stdout(false);
                }
            })?;
            #[cfg(not(target_os = "linux"))]
            let _ = window;
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("X08C Twilight failed to start");
}
