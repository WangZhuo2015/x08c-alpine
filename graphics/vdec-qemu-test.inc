// QEMU virt only. Append to mtk_vcodec_dec.c in a disposable test build.
// Exercise the actual seven decoder callbacks with the v7.3 NULL argument.
// Skip vdec_if_init and DMA. No real decoder, firmware or board access.
#include <linux/of.h>
#include <linux/init.h>
#include <linux/fs.h>
#include "vdec_drv_base.h"

static int x08_test_planes(unsigned long handle, enum vdec_set_param_type type,
			   void *value)
{
	return handle == 1 && type == SET_PARAM_FB_NUM_PLANES &&
	       *(u32 *)value == 2 ? 0 : -EINVAL;
}

static int __init x08_vdec_fh_test(void)
{
	const struct v4l2_ioctl_ops *ops = &mtk_vdec_ioctl_ops;
	struct mtk_vcodec_ctx *ctx;
	struct v4l2_m2m_ctx *m2m;
	struct mtk_vcodec_dev *dev;
	struct file *file;
	struct vdec_common_if backend = { .set_param = x08_test_planes };
	struct v4l2_format fmt = { .type = V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE };
	struct v4l2_pix_format_mplane *pix = &fmt.fmt.pix_mp;
	struct v4l2_frmsizeenum size = { .pixel_format = V4L2_PIX_FMT_H264 };
	struct v4l2_selection sel = { .type = V4L2_BUF_TYPE_VIDEO_CAPTURE,
				      .target = V4L2_SEL_TGT_COMPOSE_DEFAULT };
	struct v4l2_plane plane = {};
	struct v4l2_buffer buf = { .type = fmt.type, .length = 1,
				   .m.planes = &plane };
	int ret = -ENOMEM;

	if (!of_machine_is_compatible("linux,dummy-virt"))
		return 0;
	ctx = kzalloc(sizeof(*ctx), GFP_KERNEL);
	m2m = kzalloc(sizeof(*m2m), GFP_KERNEL);
	dev = kzalloc(sizeof(*dev), GFP_KERNEL);
	file = kzalloc(sizeof(*file), GFP_KERNEL);
	if (!ctx || !m2m || !dev || !file)
		goto out;
	ctx->dev = dev;
	mutex_init(&dev->dec_mutex);
	ctx->m2m_ctx = m2m;
	mtk_vcodec_dec_set_default_params(ctx);
	file->private_data = &ctx->fh;
	ret = -EINVAL;
	fmt.type = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE;
	pix->pixelformat = V4L2_PIX_FMT_MM21;
	if (ops->vidioc_s_fmt_vid_cap_mplane(file, NULL, &fmt) != -EINVAL)
		goto out;
	fmt.type = V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE;
	ctx->state = MTK_STATE_INIT;
	pix->width = 848;
	pix->height = 480;
	pix->pixelformat = V4L2_PIX_FMT_H264;
	pix->plane_fmt[0].sizeimage = 524288;
	if (ops->vidioc_s_fmt_vid_out_mplane(file, NULL, &fmt) ||
	    ctx->q_data[MTK_Q_DATA_SRC].coded_width != 848 ||
	    ctx->q_data[MTK_Q_DATA_SRC].coded_height != 480)
		goto out;
	m2m->out_q_ctx.q.is_busy = 1;
	pix->width = 1280;
	if (ops->vidioc_s_fmt_vid_out_mplane(file, NULL, &fmt) != -EBUSY ||
	    ctx->q_data[MTK_Q_DATA_SRC].coded_width != 848)
		goto out;
	m2m->out_q_ctx.q.is_busy = 0;
	memset(pix, 0, sizeof(*pix));
	if (ops->vidioc_g_fmt_vid_out_mplane(file, NULL, &fmt) ||
	    pix->pixelformat != V4L2_PIX_FMT_H264 || pix->num_planes != 1 ||
	    pix->plane_fmt[0].sizeimage != 524288 ||
	    ops->vidioc_enum_framesizes(file, NULL, &size) ||
	    size.type != V4L2_FRMSIZE_TYPE_STEPWISE ||
	    ops->vidioc_g_selection(file, NULL, &sel) || !sel.r.width)
		goto out;
	ctx->drv_handle = 1;
	ctx->dec_if = &backend;
	fmt.type = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE;
	pix->pixelformat = V4L2_PIX_FMT_MM21;
	pix->width = 848;
	pix->height = 480;
	if (ops->vidioc_s_fmt_vid_cap_mplane(file, NULL, &fmt) ||
	    pix->num_planes != 2 || pix->pixelformat != V4L2_PIX_FMT_MM21)
		goto out;
	ctx->picinfo.pic_w = 848;
	ctx->picinfo.pic_h = 480;
	sel.target = V4L2_SEL_TGT_COMPOSE;
	if (ops->vidioc_s_selection(file, NULL, &sel) ||
	    sel.r.width != 848 || sel.r.height != 480 ||
	    ops->vidioc_qbuf(file, NULL, &buf) != -EINVAL)
		goto out;
	ctx->state = MTK_STATE_ABORT;
	if (ops->vidioc_dqbuf(file, NULL, &buf) != -EIO ||
	    ops->vidioc_qbuf(file, NULL, &buf) != -EIO)
		goto out;
	ret = 0;
	pr_info("X08_VDEC_TEST PASS 7 callbacks, H264 848x480, busy, empty queue, abort\n");
out:
	kfree(file);
	kfree(dev);
	kfree(m2m);
	kfree(ctx);
	return ret;
}
late_initcall(x08_vdec_fh_test);
