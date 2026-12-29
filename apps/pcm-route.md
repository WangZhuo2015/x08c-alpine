# X08C 板载扬声器

## 硬件与驱动

本机原厂 vendor 的 /etc/mixer_paths.xml 中，speaker 选择 LINEOUT Mux 的 VOICE_AMP 和 LINEOUT Ext Amp Switch。原厂设备树中 PA_PDN 接 GPIO14，默认低，extamp_on 高，extamp_off 低。MT8167 的 VOICE_AMP 来自 Left DAC。应用播放立体声时应在软件中将两声道各衰减一半并相加，输出至左声道。播放设备为 hw:0,0，即 /dev/snd/pcmC0D0p。

内核基线为 [lscorcia/linux 的 mt8167s-es7243.c](https://github.com/lscorcia/linux/blob/2fb2bc1fd01cec9dce5431e88c7a78cc5dc335f5/sound/soc/mediatek/mt8167/mt8167s-es7243.c)。首次构建前从源码根目录执行以下命令，APPS 指向本目录。需要同时使用 ../x08c-audio.dtsi。

```sh
patch -p1 < "$APPS/pcm-mt8167.patch"
```

补丁仅在 xiaomi,x08c-audio 设备上启用专用声卡配置。该配置经由 mach_priv 访问板级私有数据，跳过无关的 TDM ADC 供电、MT6392 内置喇叭和备用耳机输出。GPIO14 在探测时保持低电平。由 DAPM 根据 AU_LOL 到 X08C Speaker 的通路在上电后开启功放，下电前关闭。X08C PA Active 报告驱动成功选择的 pinctrl 状态，仅允许读取。它无法测量 GPIO 实际电压、模拟信号和声压。

## 构建和静音验证

```sh
for name in pcm-route pcm-test; do
  zig cc -target aarch64-linux-musl -mcpu=cortex_a35 -Os -s -static -Wall -Wextra -Werror \
    "$name.c" -o "$OUT/$name"
done
```

在没有其他应用播放音频时执行以下命令。开机脚本会自动执行第一行，应用包仅包含 pcm-route。pcm-test 在诊断时临时传入。

```sh
/x08/apps/pcm-route enable &&
/x08/apps/pcm-route --check &&
/tmp/pcm-test --speaker
```

- enable 先选择 MT8167 Voice Amp Playback Volume 的最小档 0（−18 dB），再接通 DL1、INT ADDA 和 LINEOUT。旧内核缺少 X08C PA Active 时只配置三路数字开关。
- --check 只读核验三个数字开关、低增益和线路输出，缺少专用驱动时失败。单独执行 pcm-route 显示当前状态。
- --speaker 使用 48 kHz、16 位、双声道的 4800 帧数字零值。预期功放状态先为 0，写帧时为 1，关闭流后返回 0，包含 ASoC 可能的延迟下电等待。成功仅证明软件控制和静音写入流程，实际发声仍需另行听测。
- pcm-route mute 将 LINEOUT Mux 设为 OPEN。不要直接写功放 GPIO，也不要在旧驱动上写 Ext Spk Amp Switch。

2026-12-25 真机验收 speaker-check.log 中，低增益设置与回读、LINEOUT 选择和 4800 帧静音排空均已通过。驱动报告功放状态依次为 0、1、0，测试退出码为 0。未做实际发声听测。
