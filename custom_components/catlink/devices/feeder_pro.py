"""Read-only support for Feeder Pro devices."""

from math import isfinite

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import UnitOfMass

from .base import Device
from .mixins.logs import LogsMixin
from ..const import _LOGGER
from ..helpers import format_api_error
from functools import partial

class FeederProDevice(LogsMixin, Device):
    """Feeder Pro status and recent feeding records."""

    async def async_init(self) -> None:
        """Initialize device details and logs."""
        await super().async_init()
        await self._async_init_logs()
        self._portions = 1

    async def update_device_detail(self) -> dict:
        """Read details from the Feeder Pro endpoint."""
        response = await self.account.request(
            "token/device/feederpro/detail", {"deviceId": self.id}
        )
        data = response.get("data") if response.get("returnCode", 0) == 0 else None
        if isinstance(data, dict):
            detail = data.get("deviceInfo", data)
        else:
            detail = None
        self.detail = detail if isinstance(detail, dict) else {}
        self._handle_listeners()
        return self.detail

    async def update_logs(self) -> list:
        """Read the five most recent feeding records."""
        response = await self.account.request(
            "token/device/feederpro/stats/log/top5", {"deviceId": self.id}
        )
        data = response.get("data") if response.get("returnCode", 0) == 0 else None
        logs = data.get("feederLogTop5") if isinstance(data, dict) else None
        self.logs = (
            [log for log in logs if isinstance(log, dict)]
            if isinstance(logs, list)
            else []
        )
        self._handle_listeners()
        return self.logs

    async def food_out(self) -> dict:
        """Food out of the device."""
        api = "token/device/feederpro/v2/foodOut"
        pms = {
            "footOutNum": self.portions,
            "deviceId": self.id,
        }
        rdt = await self.account.request(api, pms, "POST_GET")
        eno = rdt.get("returnCode", 0)
        if eno:
            err_msg = format_api_error(rdt)
            _LOGGER.error("Food out failed: %s", err_msg)
            self._set_action_error(err_msg)
            return False
        await self.update_device_detail()
        _LOGGER.info("Food out: %s", [rdt, pms])
        return rdt

    async def set_child_lock(self, enable: bool, **kwargs) -> bool:
        """Sets status LED enabled"""
        api = "token/device/feederpro/keyLock/setting"
        pms = {
            "deviceId": self.id,
            "lockStatus":  "true" if enable else "false"
        }
        rdt = await self.account.request(api, pms, "POST_GET")
        eno = rdt.get("returnCode", 0)
        if eno:
            err_msg = format_api_error(rdt)
            _LOGGER.error("Lock failed: %s", err_msg)
            self._set_action_error(err_msg)
            return False
        await self.update_device_detail()
        return self.child_lock

    async def set_status_led_enabled(self, enable: bool, **kwargs) -> bool:
        """Sets status LED enabled."""
        api = "token/device/feederpro/light/indicator/setting"
        pms = {
            "deviceId": self.id,
            "status":  "00" if enable else "02"
        }
        rdt = await self.account.request(api, pms, "POST_GET")
        eno = rdt.get("returnCode", 0)
        if eno:
            err_msg = format_api_error(rdt)
            _LOGGER.error("Status LED failed: %s", err_msg)
            self._set_action_error(err_msg)
            return False
        await self.update_device_detail()
        return self.status_led_enabled

    @property
    def portions(self) -> int:
        """Return the number of portions."""
        return self._portions

    @portions.setter
    def portions(self, value: int) -> None:
        """Set the number of portions."""
        self._portions = int(value)
        _LOGGER.debug("Feeder %s portions set to %s", self.name, self._portions)

    @property
    def state(self) -> str | None:
        """Return the food dispensing status."""
        if not self.detail.get("foodOutStatus"):
            return "Ok"
        return self.detail.get("foodOutStatus")

    @property
    def weight(self) -> float | None:
        """Return the food tray weight in grams, when supplied."""
        value = self.detail.get("weight")
        if value is None or isinstance(value, bool):
            return None
        try:
            weight = float(value)
        except (TypeError, ValueError):
            return None
        return weight if isfinite(weight) else None

    @property
    def online(self) -> bool:
        """Return connectivity, accepting both list and detail formats."""
        for source in (self.detail, self.data):
            for key in ("online", "onlineStatus"):
                value = source.get(key)
                if isinstance(value, bool):
                    return value
                if value in ("ONLINE", "OFFLINE"):
                    return value == "ONLINE"
        return False

    @property
    def error(self) -> str | None:
        """Return the current device error message."""
        ret =  (
            self.detail.get("currentErrorMessage")
            or self.detail.get("error")
            or self.data.get("currentErrorMessage")
        )
        if not ret:
            ret = "No error"
        return ret

    @property
    def last_log(self) -> str | None:
        """Format the latest feeding record without missing-field placeholders."""
        log = self._last_log
        return " ".join(
            str(log[key])
            for key in ("time", "event", "firstSection", "secondSection")
            if log.get(key) is not None and log[key] != ""
        ) or None

    @property
    def last_eat_log(self) -> str | None:
        """Format the latest feeding record without missing-field placeholders."""
        log = None
        for l in self.logs:
            if l['type'] == 'EAT':
                log = l
                pass
        if log:
            ret = ""
            time = log.get('time')
            if time:
                ret = time
            event = log.get('event')
            if event:
                ret = ret + " " + event
            qty = log.get('secondSection')
            if qty:
                ret = ret + " " + qty
            time = log.get('firstSection')
            if time:
                ret = ret + " in " + time
            return ret
        else:
            return None

    @property
    def status_led_enabled(self) -> bool:
        return self.detail['indicatorLightStatus'] == 'OPEN'

    def state_attrs(self) -> dict:
        """Return additional read-only device status."""
        return {
            "auto_fill_status": self.detail.get("autoFillStatus"),
            "power_supply_status": self.detail.get("powerSupplyStatus"),
            "key_lock_status": self.detail.get("keyLockStatus"),
            "current_error_type": self.detail.get("currentErrorType"),
        }

    @property
    def child_lock(self) -> bool:
        return self.detail['keyLockStatus']

    def state_attrs(self) -> dict:
        """Return additional read-only device status."""
        return {
            "auto_fill_status": self.detail.get("autoFillStatus"),
            "power_supply_status": self.detail.get("powerSupplyStatus"),
            "key_lock_status": self.detail.get("keyLockStatus"),
            "current_error_type": self.detail.get("currentErrorType"),
        }

    @property
    def hass_sensor(self) -> dict:
        """Return status, food tray weight, errors and recent feeding records."""
        return {
            "state": {
                "icon": "mdi:information",
                "state_attrs": self.state_attrs,
            },
            "weight": {
                "name": "Food tray weight",
                "icon": "mdi:weight-gram",
                "class": SensorDeviceClass.WEIGHT,
                "unit": UnitOfMass.GRAMS,
                "state_class": SensorStateClass.MEASUREMENT,
            },
            "error": {"icon": "mdi:alert-circle"},
            "last_log": {
                "name": "Last log",
                "icon": "mdi:message",
                "state_attrs": self.last_log_attrs,
            },
            "last_eat_log": {
                "name": "Last eat log",
                "icon": "mdi:message",
            },
        }

    @property
    def hass_binary_sensor(self) -> dict:
        """Return the connectivity sensor."""
        return {"online": {"class": BinarySensorDeviceClass.CONNECTIVITY}}

    @property
    def hass_select(self) -> dict:
        """Feeder Pro controls are not exposed."""
        return {}

    @property
    def hass_button(self) -> dict:
        """Return the device buttons."""
        return {
            "feed": {
                "icon": "mdi:food",
                "async_press": self.food_out,
            }
        }

    @property
    def hass_number(self) -> dict:
        """Return the device numbers."""
        return {
            "portions": {
                "name": "Portions",
                "icon": "mdi:counter",
                "min": 1,
                "max": 10,
                "step": 1,
            }
        }

    @property
    def hass_switch(self) -> dict:
        """Return the device switches."""
        switches = {
            "status_led_enabled": {
                "name": "Status LED enabled",
                "icon": "mdi:led-outline",
                "async_turn_on": partial(self.set_status_led_enabled, True),
                "async_turn_off": partial(self.set_status_led_enabled, False),
            },
            "child_lock": {
                "name": "Child lock",
                "icon": "mdi:lock",
                "async_turn_on": partial(self.set_child_lock, True),
                "async_turn_off": partial(self.set_child_lock, False),
            },
        }
        return switches