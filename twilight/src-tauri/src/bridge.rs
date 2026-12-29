//! Narrow, bidirectional IPC to the local X08C supervisor. No listening socket,
//! no generic file/process commands and no account material in command lines.
use serde_json::{json, Value};
use std::{
    collections::HashMap,
    io::{self, BufRead, BufReader, Read, Write},
    os::unix::net::UnixStream,
    sync::{
        atomic::{AtomicU64, Ordering},
        mpsc, Arc, Mutex,
    },
    time::Duration,
};
use tauri::{AppHandle, Emitter, State};

type Reply = Result<Value, String>;
const OFFLINE: &str = "本机服务未连接";
const MAX_REPLY: u64 = 5 * 1024 * 1024;

#[derive(Clone)]
pub struct Bridge(Arc<Connection>);
struct Connection {
    output: Mutex<UnixStream>,
    waiting: Mutex<HashMap<u64, mpsc::Sender<Reply>>>,
    next: AtomicU64,
}

fn permitted(name: &str) -> bool {
    matches!(
        name,
        "shell.ready"
            | "shell.page"
            | "shell.present"
            | "shell.backlight"
            | "home.status"
            | "home.portrait"
            | "home.prefs"
            | "home.volume"
            | "music.status"
            | "music.collection"
            | "music.browse"
            | "music.cancel"
            | "music.control"
            | "camera.list"
            | "camera.source"
            | "camera.decoder"
            | "camera.pin"
            | "camera.bind"
            | "camera.play"
            | "camera.view"
            | "camera.action"
            | "camera.cancel"
            | "wifi.list"
            | "wifi.connect"
            | "ime.query"
            | "ime.commit"
            | "ime.close"
            | "muse.history"
            | "muse.earlier"
            | "muse.bookmark"
            | "muse.refresh"
            | "muse.follow"
            | "muse.attach"
            | "muse.detach"
            | "muse.pair"
            | "muse.avatar"
            | "muse.cancel"
            | "muse.send"
            | "muse.speak"
            | "muse.record"
            | "muse.review"
            | "muse.call"
            | "muse.control"
            | "muse.wake"
    )
}

impl Bridge {
    #[cfg(target_os = "linux")]
    pub fn present(&self) -> io::Result<()> {
        self.0.output.lock().unwrap().write_all(b"{\"swap\":true}\n")
    }

    pub fn new(stream: UnixStream) -> io::Result<Self> {
        stream.set_write_timeout(Some(Duration::from_secs(2)))?;
        Ok(Self(Arc::new(Connection {
            output: Mutex::new(stream),
            waiting: Mutex::new(HashMap::new()),
            next: AtomicU64::new(1),
        })))
    }

    pub fn listen(&self, app: AppHandle) -> io::Result<()> {
        let mut stream = BufReader::new(self.0.output.lock().unwrap().try_clone()?);
        let copy = self.clone();
        std::thread::Builder::new()
            .name("x08-events".into())
            .spawn(move || {
                let mut line = Vec::with_capacity(512);
                loop {
                    line.clear();
                    if stream
                        .by_ref()
                        .take(MAX_REPLY + 1)
                        .read_until(b'\n', &mut line)
                        .is_err()
                        || line.last() != Some(&b'\n')
                        || line.len() as u64 > MAX_REPLY
                    {
                        break;
                    }
                    let Ok(packet) = serde_json::from_slice::<Value>(&line) else {
                        break;
                    };
                    if packet.get("event").and_then(Value::as_str).is_some() {
                        let _ = app.emit("x08-event", packet);
                    } else {
                        copy.receive(packet);
                    }
                    if line.capacity() > 128 * 1024 {
                        line = Vec::with_capacity(512);
                    }
                }
                copy.0.waiting.lock().unwrap().clear();
                app.exit(2);
            })?;
        Ok(())
    }

    fn receive(&self, packet: Value) {
        let Some(id) = packet.get("id").and_then(Value::as_u64) else {
            return;
        };
        if let Some(tx) = self.0.waiting.lock().unwrap().remove(&id) {
            let reply = if let Some(reason) = packet.get("error").and_then(Value::as_str) {
                Err(reason.chars().take(100).collect())
            } else {
                Ok(packet.get("value").cloned().unwrap_or(Value::Null))
            };
            let _ = tx.send(reply);
        }
    }

    fn call(&self, op: String, args: Value) -> Reply {
        if !permitted(&op) || !args.is_object() {
            return Err("不支持的操作".into());
        }
        let id = self.0.next.fetch_add(1, Ordering::Relaxed);
        let mut packet =
            serde_json::to_vec(&json!({"id":id,"op":op,"args":args})).map_err(|_| "无效请求")?;
        if packet.len() > 16 * 1024 {
            return Err("输入内容过长".into());
        }
        packet.push(b'\n');
        let (tx, rx) = mpsc::channel();
        {
            let mut waiting = self.0.waiting.lock().unwrap();
            if waiting.len() >= 24 {
                return Err("请稍后重试".into());
            }
            waiting.insert(id, tx);
        }
        let sent = self.0.output.lock().unwrap().write_all(&packet);
        let result = if sent.is_err() {
            Err(OFFLINE.into())
        } else {
            // The user can keep a lens or official browser in front indefinitely.
            // Those hand-offs have an explicit cancel and are closed on parent exit.
            match op.as_str() {
                "camera.play" | "camera.bind" | "music.browse" | "muse.speak" => {
                    rx.recv().unwrap_or_else(|_| Err(OFFLINE.into()))
                }
                _ => rx
                    .recv_timeout(Duration::from_secs(match op.as_str() {
                        "muse.send" | "muse.pair" | "muse.avatar" => 200,
                        "muse.refresh" | "muse.earlier" | "wifi.connect" | "music.collection" => 80,
                        "camera.list" | "camera.source" | "wifi.list" => 35,
                        _ => 12,
                    }))
                    .unwrap_or_else(|_| Err("操作超时，请检查设备状态".into())),
            }
        };
        self.0.waiting.lock().unwrap().remove(&id);
        result
    }
}

#[tauri::command]
pub async fn rpc(state: State<'_, Bridge>, op: String, args: Value) -> Reply {
    let connection = state.inner().clone();
    tauri::async_runtime::spawn_blocking(move || connection.call(op, args))
        .await
        .unwrap_or_else(|_| Err(OFFLINE.into()))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn rejects_unscoped_commands() {
        let (socket, _peer) = UnixStream::pair().unwrap();
        let bridge = Bridge::new(socket).unwrap();
        for name in [
            "camera.exec",
            "wifi.list\n",
            "muse",
            "process.spawn",
            "shell",
            "muse.history/..",
        ] {
            assert!(bridge.call(name.into(), json!({})).is_err());
        }
        assert!(bridge.call("muse.history".into(), json!(false)).is_err());
        assert!(bridge
            .call("muse.send".into(), json!({"text":"x".repeat(16500)}))
            .is_err());
        assert!(bridge.0.waiting.lock().unwrap().is_empty());
    }
    #[test]
    fn responses_correspond_to_the_request_even_out_of_order() {
        let (socket, peer) = UnixStream::pair().unwrap();
        let bridge = Bridge::new(socket).unwrap();
        let threads = ["home.status", "muse.history"].map(|name| {
            let handle = bridge.clone();
            std::thread::spawn(move || {
                assert_eq!(handle.call(name.into(), json!({})), Ok(json!(name)))
            })
        });
        let lines: Vec<Value> = BufReader::new(peer)
            .lines()
            .take(2)
            .map(|s| serde_json::from_str(&s.unwrap()).unwrap())
            .collect();
        for item in lines.iter().rev() {
            bridge.receive(json!({"id":item["id"],"value":item["op"]}));
        }
        for t in threads {
            t.join().unwrap();
        }
        assert!(bridge.0.waiting.lock().unwrap().is_empty());
    }
}
