//! A single producer and a single reader exchange whole, immutable surfaces.
//! X11 remains the event source. Only this local WebView is painted to the LCD.
use crate::bridge::Bridge;
use gtk::{
    cairo::{Context, Format, ImageSurface},
    glib::{object::Cast, Propagation},
    prelude::{GtkWindowExt, WidgetExt},
};
use std::{
    cell::Cell,
    fs::File,
    io,
    os::fd::{AsRawFd, FromRawFd},
    sync::atomic::{AtomicU32, Ordering},
};

const W: i32 = 1280;
const H: i32 = 800;
const IMAGE: usize = (W * H * 4) as usize;
const HEADER: usize = 4096;
const LENGTH: usize = HEADER + 3 * IMAGE;

// stdout is reserved for the sealed buffer by the dedicated launcher. Detach
// it before GTK, any worker or any system library can write diagnostics.
pub fn buffer() -> io::Result<Option<File>> {
    if std::env::var_os("X08_SCANOUT").is_none() {
        return Ok(None);
    }
    let fd = unsafe { libc::fcntl(1, libc::F_DUPFD_CLOEXEC, 3) };
    if fd < 0 {
        return Err(io::Error::last_os_error());
    }
    let file = unsafe { File::from_raw_fd(fd) };
    let seals = unsafe { libc::fcntl(fd, libc::F_GET_SEALS) };
    let required = libc::F_SEAL_GROW | libc::F_SEAL_SHRINK | libc::F_SEAL_SEAL;
    if unsafe { libc::dup2(2, 1) } != 1
        || file.metadata()?.len() != LENGTH as u64
        || seals < 0
        || seals & required != required
    {
        return Err(io::ErrorKind::InvalidInput.into());
    }
    Ok(Some(file))
}

// Each region is independently owned by its Cairo surface or the mailbox.
// The launcher's seals guarantee that the mapping cannot be shortened.
struct Mapping(*mut u8, usize);
impl Mapping {
    fn publish(&self, index: usize) -> u32 {
        let shared = unsafe { &*self.0.cast::<AtomicU32>() };
        shared.swap(index as u32 | 4, Ordering::AcqRel) & 3
    }

    fn at(file: &File, offset: usize, bytes: usize) -> io::Result<Self> {
        let addr = unsafe {
            libc::mmap(
                std::ptr::null_mut(),
                bytes,
                libc::PROT_READ | libc::PROT_WRITE,
                libc::MAP_SHARED,
                file.as_raw_fd(),
                offset as libc::off_t,
            )
        };
        if addr == libc::MAP_FAILED {
            return Err(io::Error::last_os_error());
        }
        Ok(Self(addr.cast(), bytes))
    }
}
impl AsMut<[u8]> for Mapping {
    fn as_mut(&mut self) -> &mut [u8] {
        unsafe { std::slice::from_raw_parts_mut(self.0, self.1) }
    }
}
impl Drop for Mapping {
    fn drop(&mut self) {
        unsafe {
            libc::munmap(self.0.cast(), self.1);
        }
    }
}

// Tao 0.38 applies resizable=false on the *first* configure event. Xvfb
// has no window manager to send that event on map. WebKit can therefore
// start a native resize on the first press within a few pixels of an edge.
// Pin the actual GTK window before the first pointer event, independently
// of the min/max size advertised to window managers.
fn pin(view: &webkit2gtk::WebView, shell: &gtk::Window) {
    shell.set_resizable(false);
    shell.set_size_request(W, H);
    view.set_size_request(W, H);

    // A client can still issue ConfigureWindow directly on X. Restore both
    // the input origin and the allocation; a move alone need not trigger a
    // repaint. Never allocate a smaller LCD buffer or stretch a partial one.
    shell.connect_configure_event(|window, event| {
        if event.position() != (0, 0) || event.size() != (W as u32, H as u32) {
            if let Some(surface) = window.window() {
                surface.move_resize(0, 0, W, H);
            }
            window.queue_resize();
        }
        window.queue_draw();
        false
    });
    if let Some(surface) = shell.window() {
        if surface.geometry() != (0, 0, W, H) {
            surface.move_resize(0, 0, W, H);
        }
    }
}

pub fn attach(
    view: &webkit2gtk::WebView,
    buffer: Option<File>,
    bridge: Bridge,
) -> Result<(), Box<dyn std::error::Error>> {
    // Direct scanout and the XWD fallback share the same absolute touch map.
    // Lock both synchronously, before returning control to the GTK event loop.
    let shell = view.toplevel().ok_or("missing toplevel")?;
    let window = shell
        .downcast_ref::<gtk::Window>()
        .ok_or("not a GTK window")?;
    pin(view, window);
    let Some(file) = buffer else {
        return Ok(());
    };

    let control = Mapping::at(&file, 0, HEADER)?;
    let mut surfaces = Vec::new();
    for index in 0..3 {
        let bytes = Mapping::at(&file, HEADER + IMAGE * index, IMAGE)?;
        let surface = ImageSurface::create_for_data(bytes, Format::ARgb32, W, H, W * 4)?;
        surfaces.push(surface);
    }
    let drawing = Cell::new(false);
    let writer = Cell::new(0usize);
    // The host presents the completed surfaces. Xvfb only handles input,
    // so avoid a second buffered pass for its entirely hidden window.
    use gtk::glib::object::ObjectType;
    shell.set_app_paintable(true);
    unsafe { gtk::ffi::gtk_widget_set_double_buffered(shell.as_ptr(), 0) };
    view.connect_draw(move |widget, _| {
        if drawing.get() || widget.allocated_width() != W || widget.allocated_height() != H {
            return Propagation::Proceed;
        }
        let index = writer.get();
        let surface = &surfaces[index];
        let Ok(ctx) = Context::new(surface) else {
            std::process::exit(3);
        };
        drawing.set(true);
        widget.draw(&ctx);
        drawing.set(false);
        drop(ctx);
        surface.flush();
        // Index 0 is initially the writer, 1 spare, 2 reader. Bit 2 denotes
        // a fresh frame. Readers never block drawing, even with the LCD off.
        let spare = control.publish(index);
        if spare >= 3 || spare == index as u32 || bridge.present().is_err() {
            std::process::exit(3)
        }
        writer.set(spare as usize);
        Propagation::Stop
    });
    Ok(())
}
