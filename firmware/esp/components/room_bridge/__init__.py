import esphome.codegen as cg
import esphome.config_validation as cv
from esphome import pins
from esphome.components import uart
from esphome.const import CONF_ID

RoomBridge = cg.esphome_ns.namespace("room_bridge").class_("RoomBridge", cg.Component, uart.UARTComponent)
CONFIG_SCHEMA = cv.Schema({
    cv.GenerateID(): cv.declare_id(RoomBridge),
    cv.Required("primary"): cv.use_id(uart.UARTComponent),
    cv.Required("receiver"): cv.use_id(uart.UARTComponent),
    cv.Optional("secondary"): cv.use_id(uart.UARTComponent),
    cv.Required("heartbeat_pin"): pins.gpio_output_pin_schema,
}).extend(cv.COMPONENT_SCHEMA)


async def to_code(config):
    var = cg.new_Pvariable(config[CONF_ID])
    await cg.register_component(var, config)
    for name in ("primary", "receiver", "secondary"):
        if name in config:
            cg.add(getattr(var, "set_" + name)(await cg.get_variable(config[name])))
    cg.add(var.set_heartbeat(await cg.gpio_pin_expression(config["heartbeat_pin"])))
