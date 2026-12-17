from datetime import timedelta

SIGNUPS_PER_HOUR = 10  # new hubs per client address
NOTIFIES_PER_MINUTE = 60  # per hub

MAX_DEVICES_PER_HUB = 20
MAX_ACTIVITIES_PER_DEVICE = 10
MAX_CONTROLS_PER_DEVICE = 50

# A Live Activity lasts 8 hours at most, plus up to 4 on the lock screen.
ACTIVITY_MAX_AGE = timedelta(hours=12)
# Apps refresh their device record whenever they launch.
DEVICE_MAX_AGE = timedelta(days=90)
HUB_MAX_IDLE = timedelta(days=90)
