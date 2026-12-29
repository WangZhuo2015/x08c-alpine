// QEMU-only fault injection. Include at the end of mtk_vcu.c in a disposable
// second build after saving the original Image.gz. Never ship this kernel.
#include <linux/delay.h>
#include <linux/workqueue.h>
#include <linux/of.h>

struct vcu_test {
    struct mtk_vcu vcu;
    struct work_struct work;
    unsigned int mode;
    int callbacks;
    int error;
};

static int vcu_test_ack(void *data, unsigned int len, void *priv)
{
    struct vcu_test *t = priv;

    t->callbacks++;
    return 0;
}

static void vcu_test_peer(struct work_struct *work)
{
    struct vcu_test *t = container_of(work, struct vcu_test, work);
    struct mtk_vcu *v = &t->vcu;
    struct share_obj reply = { .id = IPI_VDEC_H264, .len = 4 };
    int i;

    if (!wait_event_timeout(v->get_wq[0],
                            atomic_read_acquire(&v->ipi_got[0]), HZ)) {
        t->error = 1;
        return;
    }
    if (v->user_obj[0].id != VCU_IPI_VDEC_H264 ||
        v->user_obj[0].len != 4 || v->user_obj[0].share_buf[0] != 77) {
        t->error = 2;
        return;
    }
    if (t->mode == 0)
        return;
    atomic_set(&v->ipi_got[0], 0);
    for (i = 0; i < 2; i++) {
        bool ack = t->mode == 1 ? i == 0 : i == 1;

        msleep(16);
        if (ack && t->mode != 3) {
            if (vcu_ipi_handler(v, &reply))
                t->error = 3;
        } else if (!ack && t->mode != 4) {
            atomic_set(&v->ipi_done[0], 1);
            wake_up(&v->ack_wq[0]);
        }
    }
}

static int __init vcu_wait_selftest(void)
{
    struct device *dev;
    int mode;

    if (!of_machine_is_compatible("linux,dummy-virt"))
        return 0;
    dev = root_device_register("x08c-vcu-virtual");
    if (IS_ERR(dev))
        return PTR_ERR(dev);
    for (mode = 0; mode < 5; mode++) {
        struct vcu_test *t = kzalloc(sizeof(*t), GFP_KERNEL);
        struct mtk_vcu *v;
        struct share_obj late = { .id = IPI_VDEC_H264, .len = 4 };
        bool timeout = mode == 0 || mode >= 3;
        u8 msg[4] = {77};
        int i, rc;

        if (!t)
            return -ENOMEM;
        v = &t->vcu;
        v->dev = dev;
        v->vcuid = MTK_VCU_VPUD;
        v->run.signaled = 1;
        vcu_ipi_init(v);
        init_waitqueue_head(&v->ack_wq[0]);
        init_waitqueue_head(&v->get_wq[0]);
        rc = vcu_ipi_register(&v->vpu, IPI_VDEC_H264, vcu_test_ack,
                              "x08c-test", t);
        if (rc)
            return rc;
        INIT_WORK(&t->work, vcu_test_peer);
        t->mode = mode;
        for (i = 0; i < (timeout ? 1 : 3); i++) {
            unsigned long start, ms;

            schedule_work(&t->work);
            start = jiffies;
            rc = vcu_ipi_send(&v->vpu, IPI_VDEC_H264, msg, sizeof(msg));
            ms = jiffies_to_msecs(jiffies - start);
            flush_work(&t->work);
            pr_info("X08_VCU_TEST mode=%d pass=%d rc=%d ms=%lu ack=%d err=%d\n",
                    mode, i, rc, ms, t->callbacks, t->error);
            if (t->error || v->failed[0] != timeout ||
                rc != (timeout ? -ETIMEDOUT : 0) ||
                t->callbacks != (timeout ? mode == 4 : i + 1) ||
                (timeout ? (ms < 3900 || ms > 5500) : ms > 1000))
                return -EINVAL;
        }
        if (timeout) {
            int count = t->callbacks;

            if (vcu_ipi_handler(v, &late) != -EIO ||
                t->callbacks != count ||
                vcu_ipi_send(&v->vpu, IPI_VDEC_H264, msg, sizeof(msg)) != -EIO)
                return -EINVAL;
        }
        kfree(t);
    }
    root_device_unregister(dev);
    pr_info("X08_VCU_TEST PASS 5 scenarios, late replies rejected\n");
    return 0;
}
late_initcall(vcu_wait_selftest);

