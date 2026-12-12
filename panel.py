import bpy

def get_current_step():
    return bpy.context.scene.ez_bake_steps.split(";")[bpy.context.scene.ez_bake_current_step]

def get_progress_factor():
    steps = len(bpy.context.scene.ez_bake_steps.split(";")) - 1.0
    return bpy.context.scene.ez_bake_current_step / steps

# Add a layer to the list
class OBJECT_OT_ez_bake_add_overlay_layer(bpy.types.Operator):
    bl_idname = "ez_bake.add_overlay_layer"
    bl_label = "Add Overlay"
    bl_options = {"INTERNAL", "UNDO"}

    def execute(self, context):
        context.object.ez_bake_object_props.overlay_layers.add()
        return {'FINISHED'}

# Remove a layer from the list
class OBJECT_OT_ez_bake_remove_overlay_layer(bpy.types.Operator):
    bl_idname = "ez_bake.remove_overlay_layer"
    bl_label = "Remove Layer"
    bl_options = {"INTERNAL", "UNDO"}

    index: bpy.props.IntProperty()

    def execute(self, context):
        context.object.ez_bake_object_props.overlay_layers.remove(self.index)

        return {'FINISHED'}


class OBJECT_PT_ez_bake(bpy.types.Panel):
    bl_label = "EZ bake"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "EZ bake"
    bl_context = "objectmode"
    
    def draw(self, context):
        obj = context.object
        if context.scene.ez_bake_current_step == -1 and ((obj is None) or (not obj.select_get()) or (obj.type != "MESH")):
            self.layout.label(text="No object selected")
            return
        
        obj_props = obj.ez_bake_object_props
        layout = self.layout
        
        # PROGRESS BAR
        if context.scene.ez_bake_current_step != -1:
            layout.progress(type="BAR", factor=get_progress_factor(), text=get_current_step())
            layout.enabled = False
            
        else:
            row = layout.row()
            row.emboss = "PIE_MENU"
            label = row.label(icon="OBJECT_DATA", text=obj.name)
            
            
        
        # OPERATOR BUTTON
        box = layout.row()
        box.scale_y = 2.0
        box.operator("object.ez_bake")

        # header, panel = layout.panel("ez_bake_billboard_test")
        # header.prop(obj_props, "mode", expand=True)
        # if panel:
        #     if obj_props.mode == 'BAKE':
        #         panel.label(text="Bake the object to a texture")
        #           UV map
        #           overlays?
        #     elif obj_props.mode == 'BILLBOARD':
        #         panel.label(text="Bake the object to a billboard texture")
        #        Angle
        #       Margin
                    
            

        # BILLBOARD SETTINGS
        header, panel = layout.panel("ez_bake_billboard")
        header.label(text="Billboard", icon="CAMERA_DATA")
        header.prop(obj_props, "use_billboard_mode", text="")
        if panel:
            panel.enabled = obj_props.use_billboard_mode
            row = panel.row()
            split = row.split(factor=0.5, align=True)
            split.label(text="Angle")
            split.prop(obj_props, "billboard_angle_preset", text="")
            if obj_props.billboard_angle_preset == 'CUSTOM':
                row = panel.row()
                split = row.split(factor=0.5, align=True)
                split.label(text="Custom angle")
                split.prop(obj_props, "billboard_angle", text="")
            row = panel.row()
            split = row.split(factor=0.5, align=True)
            split.label(text="Margin")
            split.prop(obj_props, "billboard_margin", text="")
            panel.separator()
            panel.operator("object.ez_bake_setup_billboard_object", icon="MESH_PLANE")
        
        # MAPS DROPDOWN
        header, panel = layout.panel("ez_bake_maps")
        header.label(text="Maps", icon="RENDERLAYERS")
        if panel:
            panel = panel.grid_flow(columns=2, row_major=True)
            panel.prop(obj_props, "bake_color")
            panel.prop(obj_props, "bake_roughness")
            panel.prop(obj_props, "bake_metallic")
            panel.prop(obj_props, "bake_normal")
            panel.prop(obj_props, "bake_ao")
            panel.prop(obj_props, "bake_emission")
            panel.prop(obj_props, "bake_alpha")
        
        # BAKE OPTIONS
        header, panel = layout.panel("ez_bake_options")
        header.label(text="Bake options", icon="SETTINGS")
        if panel:
            row = panel.row()
            row.label(text="UV Map")
            row.prop_search(obj_props, "uv_map", obj.data, "uv_layers", icon='GROUP_UVS', text="")
            
            row = panel.row()
            row.label(text="Setup/Update baked material")
            row.prop(obj_props, "setup_update_baked_material", text="")

            row = panel.row()
            row.enabled = obj_props.setup_update_baked_material
            row.label(text=" |   Add baked material modifier")
            row.prop(obj_props, "add_baked_material_modifier", text="")
            
            row = panel.row()
            row.label(text="Anti-aliasing")
            row.prop(obj_props, "anti_aliasing", text="")

            row = panel.row()
            row.label(text="Sharpening")
            row.prop(obj_props, "sharpening", text="")
            
        # FORMAT OPTIONS
        header, panel = layout.panel("ez_bake_format_options")
        header.label(text="Format options", icon="FILE_IMAGE")
        if panel:
            # SAMPLES
            row = panel.row()
            row.label(text="Samples")
            row.prop(obj_props, "samples", text="")
            # RESOLUTION
            row = panel.row()
            row.label(text="Resolution")
            row.prop(obj_props, "resolution", text="")
            # FILE FORMAT
            row = panel.row()
            row.prop(obj_props, "file_format", expand=True)

            if obj_props.file_format == "JPG":
                row = panel.row()
                row.label(text="Quality")
                row.prop(obj_props, "file_format_quality", text="")
            elif obj_props.file_format == "PNG":
                row = panel.row()
                row.label(text="Compression")
                row.prop(obj_props, "file_format_compression", text="")
            # SAVE PATH
            row = panel.row()
            row.label(text="Save path")
            row.prop(obj_props, "save_path", text="")
        
        # OVERLAYS
        header, panel = layout.panel("ez_bake_overlays")
        header.label(text="Overlays", icon="OVERLAY")
        header.prop(obj_props, "use_overlays", text="")
        if panel:
            row = panel.row()
            row.label(text="Extrusion")
            row.prop(context.scene.render.bake, "cage_extrusion", text="")

            if not obj_props.use_overlays:
                panel.active = False
            panel.operator("ez_bake.add_overlay_layer", icon="ADD")

            if len(obj_props.overlay_layers) == 0:
                panel.label(text="No overlays added")
            else:
                for layer_index in reversed(range(len(obj_props.overlay_layers))):
                    layer = obj_props.overlay_layers[layer_index]
                    row = panel.row()
#                    row.label(text=f"{layer_index}")
                    row = row.row()
                                
                    row.prop(layer, "type", expand=True, icon_only=True)
                    match layer.type:
                        case "Collection":
                            row.prop(layer, "collection", text="")
                        case "Object":
                            row.prop(layer, "object", text="")
                        case "Children":
                            row.label(text=f"{len(obj.children_recursive)} Children")
                    row.operator("ez_bake.remove_overlay_layer", icon="X", text="").index = layer_index





def register():
    bpy.utils.register_class(OBJECT_PT_ez_bake)

    bpy.utils.register_class(OBJECT_OT_ez_bake_add_overlay_layer)
    bpy.utils.register_class(OBJECT_OT_ez_bake_remove_overlay_layer)

def unregister():
    bpy.utils.unregister_class(OBJECT_PT_ez_bake)

    bpy.utils.unregister_class(OBJECT_OT_ez_bake_add_overlay_layer)
    bpy.utils.unregister_class(OBJECT_OT_ez_bake_remove_overlay_layer)

