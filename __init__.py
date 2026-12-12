import bpy
import mathutils
import os
from bpy.app.handlers import persistent

from . import panel
from . import props
from . import utils

bl_info = {
    "name": "EZ Bake",
    "description": "Automate and streamline the baking process",
    "version": (0, 2),
    "blender": (5, 2, 0),
    "location": "View3D > Sidebar > EZ Bake",
    "category": "Object"
}



# BAKING PIPELINE:
#
# bake_pre
#    FOR EACH MAP {
#       bake_setup > bake > bake_cleanup
#       bake_setup > bake > bake_cleanup
#    }
# bake_post


# everything is added to one ez_bake_macro which then runs synchronously but without blocking the ui

class OBJECT_OT_ez_bake(bpy.types.Operator):
    bl_idname = "object.ez_bake"
    bl_label = "Bake"
    bl_options = {"REGISTER", "UNDO"}

    _timer = None
    
    def execute(self, context):
        obj = context.object
        if obj is None:
            return
        
        obj_props = obj.ez_bake_object_props
        
        macro = get_macro()

        macro.define("object.ez_bake_pre")
        
        if obj_props.bake_color:
            add_bake(macro, "color")
        if obj_props.bake_roughness:
            add_bake(macro, "roughness")
        if obj_props.bake_metallic:
            add_bake(macro, "metallic")
        if obj_props.bake_normal:
            add_bake(macro, "normal")
        if obj_props.bake_ao:
            add_bake(macro, "ao")
        if obj_props.bake_emission:
            add_bake(macro, "emission")
        if obj_props.bake_alpha:
            add_bake(macro, "alpha")
        
        if obj_props.use_overlays:
            for layer_index, layer in enumerate(obj_props.overlay_layers):
                # always bake alpha, used as a mask
                add_bake(macro, "alpha", overlay_index=layer_index)
                
                if obj_props.bake_color:
                    add_bake(macro, "color", overlay_index=layer_index)
                if obj_props.bake_roughness:
                    add_bake(macro, "roughness", overlay_index=layer_index)
                if obj_props.bake_metallic:
                    add_bake(macro, "metallic", overlay_index=layer_index)
                if obj_props.bake_normal:
                    add_bake(macro, "normal", overlay_index=layer_index)
                if obj_props.bake_ao:
                    add_bake(macro, "ao", overlay_index=layer_index)
                if obj_props.bake_emission:
                    add_bake(macro, "emission", overlay_index=layer_index)
            
        
        macro.define("object.ez_bake_post")
        context.scene.ez_bake_current_step = 0

        self._bake_scene = context.scene
        self._bake_scene_state = utils.capture_bake_scene_state(context.scene)
        bpy.ops.object.ez_bake_macro("INVOKE_DEFAULT")

        self._timer = context.window_manager.event_timer_add(0.1, window=context.window)
        context.window_manager.modal_handler_add(self)

        return {'RUNNING_MODAL'}
        
    # needed to keep the macro running, otherwise it gets stuck until the user updates ui eg. via moving mouse
    def modal(self, context, event):
        if context.scene.ez_bake_steps == "":
            utils.restore_bake_scene_state(self._bake_scene, self._bake_scene_state)
            self._bake_scene = None
            self._bake_scene_state = None
            context.window_manager.event_timer_remove(self._timer)
            self._timer = None
            return {"FINISHED"}
        
        return {"PASS_THROUGH"}

NON_COLOR_MAPS = ["normal", "ao", "roughness", "metallic", "alpha"]
def setup_target_image(object, map, overlay_index):
    TARGET_IMAGE_NAME = f'{object.name}_{map}'
    if overlay_index != -1:
        TARGET_IMAGE_NAME += f"_overlay{overlay_index}"
    target_image = bpy.data.images.get(TARGET_IMAGE_NAME)
    
    if overlay_index == -1:
        alpha=False
        color=(0,0,0,1)
    else:
        alpha=True
        color=(0,0,0,0)
            
    if target_image is None:
        bpy.ops.image.new(name=TARGET_IMAGE_NAME, width=2048, height=2048, alpha=alpha, color=color)
        target_image = bpy.data.images.get(TARGET_IMAGE_NAME)
    
    if map in NON_COLOR_MAPS:
        target_image.colorspace_settings.name = "Non-Color"
    
    return target_image


def setup_target_node_frame(material):
    nodes = material.node_tree.nodes
    
    frame = nodes.get("EZ_Bake_frame")
    
    if frame is None:
        frame = nodes.new("NodeFrame")
        frame.name = "EZ_Bake_frame"
        frame.label = "EZ Bake maps"
        frame.use_custom_color = True
        frame.color = (0.2, 0.2, 0.2)
    return frame

def setup_target_node(material, map, overlay_index):
    TARGET_NODE_NAME = f'EZ_Bake_{map}'
    if overlay_index != -1:
        TARGET_NODE_NAME = f"EZ_Bake_temp_{map}_overlay{overlay_index}"
    nodes = material.node_tree.nodes
    frame = setup_target_node_frame(material)
    
    target_node = nodes.get(TARGET_NODE_NAME)
    
    if target_node is None:
        target_node = nodes.new("ShaderNodeTexImage")
        target_node.name = TARGET_NODE_NAME
        target_node.label = TARGET_NODE_NAME
        if overlay_index == -1:
            target_node.parent = frame
            # find next free space
            for i in range(10):
                location = mathutils.Vector((300 + (i * 300), -200))
                if not any(n.location_absolute == location for n in nodes):
                    target_node.location_absolute = location
                    break
        else:
            target_node.location_absolute = (300, -600)
    
    target_node.select = True
    nodes.active = target_node
    
    return target_node

MAP_INPUT_DICT = {"color": "Base Color", "alpha": "Alpha", "roughness": "Roughness", "metallic": "Metallic", "emission": "Emission Color"}
def preview_shader_node_input(material, map):
    if map in {"normal", "ao"}:
        return
    
    nodes = material.node_tree.nodes
    links = material.node_tree.links

    output_node = next((n for n in nodes if n.bl_idname == "ShaderNodeOutputMaterial"), None)
    shader_link = next((l for l in links if l.to_socket == output_node.inputs[0]), None)
    shader_node = shader_link.from_node
    shader_node.name = "EZBake_shader"
    input = shader_node.inputs.get(MAP_INPUT_DICT[map])
    
    if input.is_linked:
        links.new(input.links[0].from_socket, output_node.inputs[0])
    else:
        # create a temp node to connect to preview
        value = input.default_value
        NODE_TYPE_DICT = {"RGBA": "ShaderNodeRGB", "VALUE": "ShaderNodeValue"}
        temp_node = nodes.new(NODE_TYPE_DICT[input.type])
        temp_node.name = "EZ_Bake_temp"
        temp_node.outputs[0].default_value = value
        
        links.new(temp_node.outputs[0], output_node.inputs[0])

def reconnect_shader_node_to_output(material):
    nodes = material.node_tree.nodes
    links = material.node_tree.links
    output_node = next((n for n in nodes if n.bl_idname == "ShaderNodeOutputMaterial"), None)
    shader_node = next((n for n in nodes if n.name == "EZBake_shader"), None)
    links.remove(output_node.inputs[0].links[0])
    links.new(shader_node.outputs[0], output_node.inputs[0])

def cleanup_temp_nodes(material):
    nodes = material.node_tree.nodes
    
    for n in nodes:
        if n.name.startswith("EZ_Bake_temp"):
            nodes.remove(n)

def setup_overlay(object, overlay_index):
    overlay_layer = object.ez_bake_object_props.overlay_layers[overlay_index]
    
    match overlay_layer.type:
        case "Object":
            bpy.ops.object.select_all(action="DESELECT")
            overlay_layer.object.select_set(True)
            object.select_set(True)
            bpy.context.view_layer.objects.active = object
        case "Collection":
            bpy.ops.object.select_all(action="DESELECT")
            for obj in overlay_layer.collection.objects:
                obj.select_set(True)
            object.select_set(True)
            bpy.context.view_layer.objects.active = object
        case "Children":
            bpy.ops.object.select_all(action="DESELECT")
            for obj in object.children_recursive:
                obj.select_set(True)
            object.select_set(True)
            bpy.context.view_layer.objects.active = object



def overlay_image(base_image, overlay_image, mask_image, map, obj_props):
    viewer_window = utils.ensure_viewer_in_image_editor()
    node_group = bpy.data.node_groups.new("EZ_Bake_overlay_comp", "CompositorNodeTree")
    bpy.context.scene.render.compositor_device = "GPU"
    bpy.context.scene.compositing_node_group = node_group

    nodes = node_group.nodes
    links = node_group.links

    to_remove = [node_group]

    node_group.interface.new_socket(name="Image", in_out='OUTPUT', socket_type='NodeSocketColor')

    # IMAGE NODES
    base_image_node = nodes.new("CompositorNodeImage")
    base_image_node.image = base_image

    overlay_image_node = nodes.new("CompositorNodeImage")
    overlay_image_node.image = overlay_image

    mask_image_node = nodes.new("CompositorNodeImage")
    mask_image_node.image = mask_image

    mask_node = mask_image_node

    # ANTI-ALIAS THE OVERLAY MASK
    if obj_props and obj_props.anti_aliasing > 0.0:
        script_path = bpy.utils.script_path_user()
        node_group_file = os.path.join(script_path, "addons", "EZBake", "node_groups.blend")
        with bpy.data.libraries.load(node_group_file, link=False) as (data_from, data_to):
            data_to.node_groups = ["Fake anti-aliasing"]

        anti_aliasing = nodes.new("CompositorNodeGroup")
        anti_aliasing.node_tree = bpy.data.node_groups["Fake anti-aliasing"]
        anti_aliasing.inputs.get("Factor").default_value = obj_props.anti_aliasing
        links.new(mask_node.outputs[0], anti_aliasing.inputs.get("Image"))
        to_remove.append(anti_aliasing.node_tree)
        mask_node = anti_aliasing
    
    # OVERLAY
    alpha_over = nodes.new("CompositorNodeAlphaOver")
    links.new(base_image_node.outputs[0], alpha_over.inputs.get("Background"))
    links.new(overlay_image_node.outputs[0], alpha_over.inputs.get("Foreground"))
    links.new(mask_node.outputs[0], alpha_over.inputs.get("Factor"))
    last_node = alpha_over

    # SHARPENING
    if obj_props and obj_props.sharpening > 0.0:
        sharpening = nodes.new("CompositorNodeFilter")
        sharpening.inputs.get("Type").default_value = "Diamond Sharpen"
        sharpening.inputs.get("Factor").default_value = obj_props.sharpening
        links.new(last_node.outputs[0], sharpening.inputs.get("Image"))
        last_node = sharpening

    
    # CONVERT RESULT TO VIEW SPACE (VIEWER NODE QUIRK)
    if map not in NON_COLOR_MAPS:
        convert = nodes.new("CompositorNodeConvertColorSpace")
        convert.to_color_space = "sRGB"
        links.new(last_node.outputs[0], convert.inputs.get("Image"))
        last_node = convert
    
    viewer = nodes.new("CompositorNodeViewer")
    viewer.location = (600, 0)
    links.new(last_node.outputs[0], viewer.inputs[0])

    output = nodes.new("NodeGroupOutput")
    output.location = (600, 100)
    links.new(last_node.outputs[0], output.inputs[0])

    bpy.ops.render.render(animation=False, write_still=False, use_viewport=False)
    
    viewer = bpy.data.images.get("Viewer Node")
    base_image.pixels = viewer.pixels
    
    for ng in to_remove:
        bpy.data.node_groups.remove(ng)
    bpy.data.images.remove(overlay_image)
    

    # with bpy.context.temp_override(window=viewer_window):
    #     bpy.ops.wm.window_close()
   
class OBJECT_OT_ez_bake_setup(bpy.types.Operator):
    bl_idname = "object.ez_bake_setup"
    bl_label = "bake setup"
    bl_options = {"INTERNAL"}
    
    map: bpy.props.StringProperty()
    overlay_index: bpy.props.IntProperty()
    
    def execute(self, context):
        obj = context.object
        
        # setup target image and nodes
        for mat in obj.data.materials:
            if map != "normal":
                preview_shader_node_input(mat, self.map)
            
            target_image = setup_target_image(obj, self.map, self.overlay_index)
            
            target_node = setup_target_node(mat, self.map, self.overlay_index)
            target_node.image = target_image
        # setup correct preview in overlay object
        if self.overlay_index != -1:
            layer = obj.ez_bake_object_props.overlay_layers[self.overlay_index]
            match layer.type:
                case "Object":
                    for mat in layer.object.data.materials:
                        preview_shader_node_input(mat, self.map)
                case "Collection":
                    for o in layer.collection.objects:
                        for mat in o.data.materials:
                            preview_shader_node_input(mat, self.map)
                case "Children":
                    for o in obj.children_recursive:
                        for mat in o.data.materials:
                            preview_shader_node_input(mat, self.map)
                    
        
        # setup overlay and related bake settings
        context.scene.render.bake.use_clear = True
        if self.overlay_index != -1:
            context.scene.render.bake.use_selected_to_active = True
            context.scene.render.bake.margin = 0
            setup_overlay(obj, self.overlay_index)
        else:
            context.scene.render.bake.use_selected_to_active = False
            context.scene.render.bake.margin = 16
        
            
        return {'FINISHED'}

def add_bake(macro, map, overlay_index=-1):
    setup = macro.define("object.ez_bake_setup")
    setup.properties.map = map
    setup.properties.overlay_index = overlay_index
    
    bake = macro.define("object.bake")
    bake.properties.type = "EMIT"
    if map == "normal":
        bake.properties.type = "NORMAL"
    elif map == "ao":
        bake.properties.type = "AO"
    
    cleanup = macro.define("object.ez_bake_cleanup")
    cleanup.properties.map = map
    cleanup.properties.overlay_index = overlay_index
    
    
    message = f"Baking {map}"
    if overlay_index != -1:
        message += " overlay"
    message += "..."
    message += ";"
    
    bpy.context.scene.ez_bake_steps += message

def get_macro():
    class OBJECT_OT_ez_bake_macro(bpy.types.Macro):
        bl_idname = "object.ez_bake_macro"
        bl_label = "EZ Bake Macro"
        bl_options = {"UNDO"}
        
        @classmethod
        def poll(cls, context):
            return context.active_object is not None
    
    if hasattr(bpy.types, "OBJECT_OT_ez_bake_macro"):
        bpy.utils.unregister_class(bpy.types.OBJECT_OT_ez_bake_macro)
    
    bpy.utils.register_class(OBJECT_OT_ez_bake_macro)
    macro = OBJECT_OT_ez_bake_macro
    
    return macro

class OBJECT_OT_ez_bake_cleanup(bpy.types.Operator):
    bl_idname = "object.ez_bake_cleanup"
    bl_label = "bake cleanup"
    bl_options = {"INTERNAL"}
    
    overlay_index: bpy.props.IntProperty()
    map: bpy.props.StringProperty()
    
    def execute(self, context):
        obj = context.object
        obj_props = obj.ez_bake_object_props
        
        for mat in obj.data.materials:
            reconnect_shader_node_to_output(mat)
            cleanup_temp_nodes(mat)
        if self.overlay_index != -1:
            layer = obj.ez_bake_object_props.overlay_layers[self.overlay_index]
            match layer.type:
                case "Object":
                    for mat in layer.object.data.materials:
                        reconnect_shader_node_to_output(mat)
                        cleanup_temp_nodes(mat)
                case "Collection":
                    for o in layer.collection.objects:
                        for mat in o.data.materials:
                            reconnect_shader_node_to_output(mat)
                            cleanup_temp_nodes(mat)
                case "Children":
                    for o in obj.children_recursive:
                        for mat in o.data.materials:
                            reconnect_shader_node_to_output(mat)
                            cleanup_temp_nodes(mat)
            
            # this needs to be changed to allow overlays to increase base object's baked alpha. maybe add a mode toggle?
            if self.map != "alpha":
                overlay_image(bpy.data.images.get(f"{obj.name}_{self.map}"), bpy.data.images.get(f"{obj.name}_{self.map}_overlay{self.overlay_index}"), bpy.data.images.get(f"{obj.name}_alpha_overlay{self.overlay_index}"), self.map, obj_props)
        
        if not (self.overlay_index != -1 and self.map == "alpha"):
            image = bpy.data.images.get(f"{obj.name}_{self.map}")
            utils.persist_baked_image(image, obj, self.map, obj_props, context.scene)
            
        
        context.scene.ez_bake_current_step += 1
        return {'FINISHED'}

class OBJECT_OT_ez_bake_pre(bpy.types.Operator):
    bl_idname = "object.ez_bake_pre"
    bl_label = "first bake setup - before running any bakes"
    bl_options = {"INTERNAL"}
    
    def execute(self, context):
        utils.disable_baked_material_modifier(context.object)
        context.scene.render.engine = "CYCLES"
        context.scene.cycles.samples = context.object.ez_bake_object_props.samples
        # todo: set resolution to the selected value, but keep the original resolution for later restoration
        context.scene.render.resolution_x = int(context.object.ez_bake_object_props.resolution)
        context.scene.render.resolution_y = int(context.object.ez_bake_object_props.resolution)
        context.scene.render.resolution_percentage = 100
        
        return {'FINISHED'}

def setup_update_baked_material(obj):
    material = bpy.data.materials.get(obj.name)
    is_new_material = material is None
    if material is None:
        material = bpy.data.materials.new(name=obj.name)
    material.use_nodes = True
    nodes = material.node_tree.nodes
    links = material.node_tree.links

    if is_new_material:
        nodes.clear()

    principled_bsdf = next(
        (node for node in nodes if node.bl_idname == "ShaderNodeBsdfPrincipled"),
        None,
    )
    if principled_bsdf is None:
        principled_bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    principled_bsdf.location = (0, 100)

    material_output = next(
        (node for node in nodes if node.bl_idname == "ShaderNodeOutputMaterial"),
        None,
    )
    if material_output is None:
        material_output = nodes.new(type="ShaderNodeOutputMaterial")
        links.new(principled_bsdf.outputs["BSDF"], material_output.inputs["Surface"])
    material_output.location = (350, 100)

    bake_props = obj.ez_bake_object_props
    bake_maps = {
        "color": bake_props.bake_color,
        "ao": bake_props.bake_ao,
        "alpha": bake_props.bake_alpha,
        "emission": bake_props.bake_emission,
        "roughness": bake_props.bake_roughness,
        "metallic": bake_props.bake_metallic,
        "normal": bake_props.bake_normal,
    }
    locations = {
        "color": (-700, 400),
        "ao": (-700, 100),
        "roughness": (-700, -200),
        "metallic": (-700, -500),
        "normal": (-700, -800),
        "alpha": (-700, -1100),
        "emission": (-700, -1400),
    }

    for map_name, enabled in bake_maps.items():
        image = bpy.data.images.get(f"{obj.name}_{map_name}") if enabled else None
        texture_nodes = [
            node for node in nodes
            if node.bl_idname == "ShaderNodeTexImage"
            and node.image is not None
            and node.image.name == f"{obj.name}_{map_name}"
        ]

        if image is None:
            for texture_node in texture_nodes:
                nodes.remove(texture_node)
            managed_node = nodes.get(f"EZBake_baked_{map_name}")
            if managed_node is not None:
                nodes.remove(managed_node)
            if map_name == "normal":
                normal_node = nodes.get("EZBake_baked_normal_map")
                if normal_node is not None:
                    nodes.remove(normal_node)
            continue

        texture_node = nodes.get(f"EZBake_baked_{map_name}")
        if texture_node is None:
            texture_node = texture_nodes[0] if texture_nodes else nodes.new(type="ShaderNodeTexImage")
        for duplicate_node in texture_nodes:
            if duplicate_node != texture_node:
                nodes.remove(duplicate_node)
        texture_node.name = f"EZBake_baked_{map_name}"
        texture_node.label = f"Baked {map_name.title()}"
        texture_node.image = image
        texture_node.location = locations[map_name]

        if map_name == "normal":
            normal_map_node = nodes.get("EZBake_baked_normal_map")
            if normal_map_node is None:
                normal_map_node = nodes.new(type="ShaderNodeNormalMap")
            normal_map_node.location = (-350, -800)
            for link in list(normal_map_node.inputs["Color"].links):
                links.remove(link)
            links.new(texture_node.outputs["Color"], normal_map_node.inputs["Color"])
            target_input = principled_bsdf.inputs.get("Normal")
            source_socket = normal_map_node.outputs["Normal"]
        else:
            target_input = principled_bsdf.inputs.get(MAP_INPUT_DICT.get(map_name, ""))
            source_socket = texture_node.outputs.get("Color")

        if target_input is not None and source_socket is not None:
            for link in list(target_input.links):
                links.remove(link)
            links.new(source_socket, target_input)

        if map_name in NON_COLOR_MAPS:
            image.colorspace_settings.name = "Non-Color"

    color_node = nodes.get("EZBake_baked_color")
    ao_node = nodes.get("EZBake_baked_ao")
    ao_multiply_node = nodes.get("EZBake_baked_ao_multiply")
    if color_node is not None and ao_node is not None:
        if ao_multiply_node is None:
            ao_multiply_node = nodes.new(type="ShaderNodeMixRGB")
            ao_multiply_node.name = "EZBake_baked_ao_multiply"
        ao_multiply_node.label = "AO Multiply"
        ao_multiply_node.blend_type = "MULTIPLY"
        ao_multiply_node.inputs["Fac"].default_value = 1.0
        ao_multiply_node.location = (-350, 400)
        for socket in (ao_multiply_node.inputs["Color1"], ao_multiply_node.inputs["Color2"]):
            for link in list(socket.links):
                links.remove(link)
        links.new(color_node.outputs["Color"], ao_multiply_node.inputs["Color1"])
        links.new(ao_node.outputs["Color"], ao_multiply_node.inputs["Color2"])
        base_color_input = principled_bsdf.inputs.get("Base Color")
        for link in list(base_color_input.links):
            links.remove(link)
        links.new(ao_multiply_node.outputs["Color"], base_color_input)
    elif ao_multiply_node is not None:
        nodes.remove(ao_multiply_node)

    emission_strength = principled_bsdf.inputs.get("Emission Strength")
    if emission_strength is not None and bake_maps["emission"] and bpy.data.images.get(f"{obj.name}_emission"):
        emission_strength.default_value = 1.0


def add_baked_material_modifier(obj, material):
    node_group = bpy.data.node_groups.get("EZBake")
    if node_group is None:
        node_group_file = os.path.join(os.path.dirname(__file__), "node_groups.blend")
        with bpy.data.libraries.load(node_group_file, link=False) as (data_from, data_to):
            data_to.node_groups = ["EZBake"]
        node_group = bpy.data.node_groups.get("EZBake")

    material_socket = next(
        socket
        for socket in node_group.interface.items_tree
        if socket.item_type == "SOCKET"
        and socket.in_out == "INPUT"
        and socket.name == "Material"
        and socket.socket_type == "NodeSocketMaterial"
    )

    modifier = next(
        (
            modifier for modifier in obj.modifiers
            if modifier.type == "NODES"
            and (modifier.name == "EZBake" or modifier.node_group == node_group)
        ),
        None,
    )
    if modifier is None:
        modifier = obj.modifiers.new(name="EZBake", type="NODES")

    modifier.node_group = node_group
    if hasattr(modifier, "use_pin_to_last"):
        modifier.use_pin_to_last = True

    modifier_properties = getattr(modifier, "properties", None)
    modifier_inputs = getattr(modifier_properties, "inputs", None)
    modifier_input = getattr(modifier_inputs, material_socket.identifier, None)
    if modifier_input is not None:
        modifier_input.value = material
    else:
        modifier[material_socket.identifier] = material
    modifier.show_viewport = True
    modifier.show_render = True
    return modifier


class OBJECT_OT_ez_bake_post(bpy.types.Operator):
    bl_idname = "object.ez_bake_post"
    bl_label = "final bake cleanup - after running all bakes"
    bl_options = {"INTERNAL"}
    
    def execute(self, context):
        obj = context.object
        obj_props = obj.ez_bake_object_props
        
        context.scene.ez_bake_current_step = -1
        context.scene.ez_bake_steps = ""
        
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        
        # remove overlay mask img clutter
        for i in range(len(obj.ez_bake_object_props.overlay_layers)):
            mask_image = bpy.data.images.get(f"{obj.name}_alpha_overlay{i}")
            if mask_image:
                bpy.data.images.remove(mask_image)

        if obj_props.setup_update_baked_material:
            setup_update_baked_material(obj)

        if not obj_props.add_baked_material_modifier or not obj_props.setup_update_baked_material:
            modifier = utils.get_baked_material_modifier(obj)
            if modifier is not None:
                obj.modifiers.remove(modifier)
        elif obj_props.setup_update_baked_material:
            baked_material = bpy.data.materials.get(obj.name)
            if baked_material is None:
                self.report({"WARNING"}, "No baked material found; enable Setup/Update Baked Material")
            else:
                try:
                    add_baked_material_modifier(obj, baked_material)
                except (OSError, RuntimeError) as error:
                    self.report({"WARNING"}, f"Could not add baked material modifier: {error}")
        
        return {'FINISHED'}


@persistent
def reset_progress(dummy):
    scene = bpy.context.scene
    scene.ez_bake_current_step = -1
    scene.ez_bake_steps = ""

def register():
    panel.register()
    props.register()
    
    bpy.utils.register_class(OBJECT_OT_ez_bake)
    
    bpy.utils.register_class(OBJECT_OT_ez_bake_pre)
    bpy.utils.register_class(OBJECT_OT_ez_bake_post)
    
    bpy.utils.register_class(OBJECT_OT_ez_bake_setup)
    bpy.utils.register_class(OBJECT_OT_ez_bake_cleanup)
    
    bpy.types.Scene.ez_bake_steps = bpy.props.StringProperty(default="")
    bpy.types.Scene.ez_bake_current_step = bpy.props.IntProperty(default=-1)

    bpy.app.handlers.load_post.append(reset_progress)


def unregister():
    panel.unregister()
    props.unregister()
    
    bpy.utils.unregister_class(OBJECT_OT_ez_bake)
    
    bpy.utils.unregister_class(OBJECT_OT_ez_bake_pre)
    bpy.utils.unregister_class(OBJECT_OT_ez_bake_post)
    
    bpy.utils.unregister_class(OBJECT_OT_ez_bake_setup)
    bpy.utils.unregister_class(OBJECT_OT_ez_bake_cleanup)

    if reset_progress in bpy.app.handlers.load_post:
      bpy.app.handlers.load_post.remove(reset_progress)
    

if __name__ == "__main__":
    register()
