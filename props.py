import bpy
import math

class EzBakeOverlayLayer(bpy.types.PropertyGroup):
    enabled: bpy.props.BoolProperty(name="Enabled", default=True)
    type: bpy.props.EnumProperty(items=[("Object", "Object", "Object", "OBJECT_DATA", 0), ("Collection", "Collection", "Collection", "OUTLINER_COLLECTION", 1), ("Children", "Children", "Children", "OUTLINER", 2)])
    object: bpy.props.PointerProperty(type=bpy.types.Object)
    collection: bpy.props.PointerProperty(type=bpy.types.Collection)

class EzBakeObjectProps(bpy.types.PropertyGroup):
    use_billboard_mode: bpy.props.BoolProperty(
        name="Enable Billboard mode",
        description="Enable billboard settings",
        default=False)
    
    mode: bpy.props.EnumProperty(
        name="Mode",
        items=[
            ('BAKE', "Bake", "Bake the object to a texture"),
            ('BILLBOARD', "Billboard", "Bake the object to a billboard texture"),
        ]
    )
    billboard_angle_preset: bpy.props.EnumProperty(
        name="Angle Preset",
        description="Choose a side view preset or set a custom angle",
        items=[
            ('TOP', "Top", "Top view"),
            ('BOTTOM', "Bottom", "Bottom view"),
            ('FRONT', "Front", "Front view"),
            ('BACK', "Back", "Back view"),
            ('LEFT', "Left", "Left view"),
            ('RIGHT', "Right", "Right view"),
            ('CUSTOM', "Custom", "Set a custom Euler angle"),
        ],
        default='FRONT')
    billboard_angle: bpy.props.FloatVectorProperty(
        name="Angle",
        description="Euler rotation for the billboard view",
        subtype='EULER',
        size=3,
        default=(math.radians(90), 0.0, 0.0))
    billboard_margin: bpy.props.IntProperty(
        name="Margin",
        description="Padding around the object as a percentage of image dimensions",
        min=0,
        max=100,
        default=10,
        subtype="PERCENTAGE")

    resolution: bpy.props.EnumProperty(
        name="Resolution",
        items=[
            ('512', "512", "512 x 512"),
            ('1024', "1024", "1024 x 1024"),
            ('2048', "2048", "2048 x 2048"),
            ('4096', "4096", "4096 x 4096"),
            ('8192', "8192", "8192 x 8192"),
        ],
        default='2048'
    )
    
    file_format: bpy.props.EnumProperty(
        items=[
            ('JPG', 'JPG', 'JPG File format'),
            ('PNG', 'PNG', 'PNG File format')],
        name="File format", description="File format to use for the baked texture",
        default='JPG')

    file_format_quality: bpy.props.IntProperty(name="JPG Quality", min=10, max=100, default=98, subtype="PERCENTAGE")
    file_format_compression: bpy.props.IntProperty(name="PNG Compression", min=0, max=100, default=15, subtype="PERCENTAGE")
    
    save_path: bpy.props.StringProperty(name="Save Path", description="Folder to save baked images to. Use // for relative path, leave empty to disable (image will be packed into .blend file)", default="")

    samples: bpy.props.IntProperty(
        name="Samples",
        description="""Number of samples to use for baking. Lower=Faster, Higher=Less noise""",
        default=8, min=1)

    anti_aliasing: bpy.props.FloatProperty(name="Anti-aliasing strength", default=0.8, min=0.0, max=1.0, subtype="FACTOR")
    sharpening: bpy.props.FloatProperty(name="Sharpening strength", default=0.0, min=0.0, max=1.0, subtype="FACTOR")

    uv_map: bpy.props.StringProperty(
        name="UV Map", description="UV map to use for baking", default="UVMap")

    bake_color: bpy.props.BoolProperty(
        name="Color", description="Bake the color map", default=True)
    bake_roughness: bpy.props.BoolProperty(
        name="Roughness", description="Bake the roughness map", default=True)
    bake_metallic: bpy.props.BoolProperty(
        name="Metallic", description="Bake the metallic map", default=True)
    bake_normal: bpy.props.BoolProperty(
        name="Normal", description="Bake the normal map", default=True)
    bake_ao: bpy.props.BoolProperty(
        name="Ambient Occlusion", description="Bake the ambient occlusion map", default=False)
    bake_emission: bpy.props.BoolProperty(
        name="Emission", description="Bake the emission map", default=False)
    bake_alpha: bpy.props.BoolProperty(
        name="Alpha", description="Bake the alpha map", default=False)
        
    use_overlays: bpy.props.BoolProperty(
        name="Use overlays", default=False)
    overlay_layers: bpy.props.CollectionProperty(
        type=EzBakeOverlayLayer)
        
    setup_update_baked_material: bpy.props.BoolProperty(name="Setup/Update Baked Material", default=True)
    add_baked_material_modifier: bpy.props.BoolProperty(name="Add Baked Material Modifier", default=True)



def register():
    bpy.utils.register_class(EzBakeOverlayLayer)

    bpy.utils.register_class(EzBakeObjectProps)
    bpy.types.Object.ez_bake_object_props = bpy.props.PointerProperty(type=EzBakeObjectProps)


def unregister():
    bpy.utils.unregister_class(EzBakeOverlayLayer)

    bpy.utils.unregister_class(EzBakeObjectProps)
