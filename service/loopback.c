// Native Linux ioctl structures for the v4l2loopback output. The driver
// reports STREAMON/OFF, so mere device enumeration never starts the camera.
#include <errno.h>
#include <linux/videodev2.h>
#include <string.h>
#include <sys/ioctl.h>

#define CLIENT_USAGE (V4L2_EVENT_PRIVATE_START + 0x08e00001)

int configure(int fd, unsigned width, unsigned height, unsigned fps)
{
    struct v4l2_capability caps = {0};
    if (ioctl(fd, VIDIOC_QUERYCAP, &caps) < 0)
        return -1;
    if (strcmp((char *)caps.driver, "v4l2 loopback") ||
        strcmp((char *)caps.card, "Tuxera")) {
        errno = ENODEV;
        return -1;
    }

    struct v4l2_format fmt = {
        .type = V4L2_BUF_TYPE_VIDEO_OUTPUT,
        .fmt.pix = {
            .width = width, .height = height, .pixelformat = V4L2_PIX_FMT_NV12,
            .field = V4L2_FIELD_NONE, .colorspace = V4L2_COLORSPACE_REC709,
            .bytesperline = width, .sizeimage = width * height * 3 / 2,
        },
    };
    if (ioctl(fd, VIDIOC_S_FMT, &fmt) < 0)
        return -1;
    if (fmt.fmt.pix.width != width || fmt.fmt.pix.height != height ||
        fmt.fmt.pix.pixelformat != V4L2_PIX_FMT_NV12 || fmt.fmt.pix.bytesperline != width) {
        errno = EINVAL;
        return -1;
    }
    struct v4l2_streamparm parm = {
        .type = V4L2_BUF_TYPE_VIDEO_OUTPUT,
        .parm.output.timeperframe = {1, fps},
    };
    if (ioctl(fd, VIDIOC_S_PARM, &parm) < 0)
        return -1;
    struct v4l2_event_subscription sub = {
        .type = CLIENT_USAGE, .flags = V4L2_EVENT_SUB_FL_SEND_INITIAL,
    };
    return ioctl(fd, VIDIOC_SUBSCRIBE_EVENT, &sub);
}

int client_active(int fd)
{
    struct v4l2_event event;
    if (ioctl(fd, VIDIOC_DQEVENT, &event) < 0)
        return -1;
    return event.u.data[0] != 0;
}
