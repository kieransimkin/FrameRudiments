/* Native offline host: input buffers and built-in SPIR-V come from the Python owner. */
#include <vulkan/vulkan.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { MAX_DEVICES = 32, MAX_QUEUE_FAMILIES = 32, MAX_EXTENSIONS = 256, MAX_CASES = 16, MAX_SHADER = 65536,
       MAX_OUTPUT = 32 * 1024 * 1024, MAX_BUFFER_ALLOCATION = 16 * 1024 * 1024, MAX_KEYS = 8 };
struct buffer { VkBuffer buffer; VkDeviceMemory memory; void *mapped; };
struct fixture_case {
    float progress; uint32_t shape; float feather, cx, cy, zoom_or_tolerance; uint32_t key_count; float softness;
    uint32_t pad[2], keys[MAX_KEYS];
};
struct push { uint32_t width, height; struct fixture_case config; };
_Static_assert(sizeof(struct fixture_case) == 72 && sizeof(struct push) == 80 &&
               offsetof(struct push, config.keys) == 48, "Unexpected transition ABI");

static size_t read_file(const char *name, void *data, size_t limit) {
    FILE *f = fopen(name, "rb");
    if (!f) return 0;
    size_t n = fread(data, 1, limit, f);
    int valid = fgetc(f) == EOF && !ferror(f);
    if (fclose(f)) valid = 0;
    return valid ? n : 0;
}

static VkResult make_buffer(VkDevice device, const VkPhysicalDeviceMemoryProperties *props,
                            VkDeviceSize bytes, struct buffer *out, VkDeviceSize *allocated) {
    VkBufferCreateInfo info = { .sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO, .size = bytes,
        .usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT, .sharingMode = VK_SHARING_MODE_EXCLUSIVE };
    VkResult result = vkCreateBuffer(device, &info, NULL, &out->buffer);
    if (result != VK_SUCCESS) return result;
    VkMemoryRequirements req;
    vkGetBufferMemoryRequirements(device, out->buffer, &req);
    VkMemoryPropertyFlags flags = VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
    uint32_t i = 0;
    while (i < props->memoryTypeCount && (!(req.memoryTypeBits & (1u << i)) ||
           (props->memoryTypes[i].propertyFlags & flags) != flags)) ++i;
    if (i == props->memoryTypeCount || req.size > MAX_BUFFER_ALLOCATION) return VK_ERROR_FEATURE_NOT_PRESENT;
    VkMemoryAllocateInfo alloc = { .sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,
        .allocationSize = req.size, .memoryTypeIndex = i };
    result = vkAllocateMemory(device, &alloc, NULL, &out->memory);
    if (result != VK_SUCCESS) return result;
    *allocated += req.size;
    result = vkBindBufferMemory(device, out->buffer, out->memory, 0);
    if (result != VK_SUCCESS) return result;
    return vkMapMemory(device, out->memory, 0, bytes, 0, &out->mapped);
}

static unsigned long bounded_number(const char *arg, unsigned long limit) {
    if (!*arg || *arg < '0' || *arg > '9') return limit + 1;
    char *end;
    unsigned long value = strtoul(arg, &end, 10);
    return *end || value > limit ? limit + 1 : value;
}

/* Sanitize line-oriented evidence; device names are not commands or paths. */
static void print_name(const char *text) {
    for (size_t n = 0; n < VK_MAX_PHYSICAL_DEVICE_NAME_SIZE && text[n]; n++) {
        unsigned char c = (unsigned char)text[n];
        putchar(c >= 32 && c < 127 ? c : '?');
    }
    putchar('\n');
}

#define CHECK(call) do { VkResult _r = (call); if (_r != VK_SUCCESS) { \
    fprintf(stderr, "%s: VkResult %d\n", #call, (int)_r); goto cleanup; } } while (0)

static int has_extension(const VkExtensionProperties *entries, uint32_t count, const char *name) {
    for (uint32_t i = 0; i < count; i++) {
        if (!strcmp(entries[i].extensionName, name)) return 1;
    }
    return 0;
}

static VkResult open_instance(VkInstance *instance, int telemetry, int identity, uint32_t *api, int *properties2_khr) {
    *api = VK_API_VERSION_1_0;
    *properties2_khr = 0;
    const char *extension = VK_KHR_GET_PHYSICAL_DEVICE_PROPERTIES_2_EXTENSION_NAME;
    if (telemetry && !identity) {
        VkExtensionProperties entries[MAX_EXTENSIONS];
        uint32_t count = MAX_EXTENSIONS;
        if (vkEnumerateInstanceExtensionProperties(NULL, &count, entries) == VK_SUCCESS)
            *properties2_khr = has_extension(entries, count, extension);
    }
    if ((telemetry || identity) && !*properties2_khr) {
        PFN_vkEnumerateInstanceVersion version =
            (PFN_vkEnumerateInstanceVersion)vkGetInstanceProcAddr(VK_NULL_HANDLE, "vkEnumerateInstanceVersion");
        uint32_t available = 0;
        if (version && version(&available) == VK_SUCCESS && available >= VK_API_VERSION_1_1)
            *api = VK_API_VERSION_1_1;
    }
    VkApplicationInfo app = { .sType = VK_STRUCTURE_TYPE_APPLICATION_INFO, .apiVersion = *api,
                              .pApplicationName = "FrameRudiments offline transitions" };
    VkInstanceCreateInfo info = { .sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO, .pApplicationInfo = &app,
        .enabledExtensionCount = (uint32_t)*properties2_khr,
        .ppEnabledExtensionNames = *properties2_khr ? &extension : NULL };
    VkResult result = vkCreateInstance(&info, NULL, instance);
    if ((result == VK_ERROR_EXTENSION_NOT_PRESENT || result == VK_ERROR_INCOMPATIBLE_DRIVER) &&
            (*properties2_khr || *api != VK_API_VERSION_1_0))
        return open_instance(instance, 0, 0, api, properties2_khr);
    return result;
}

static int enumerate_devices(VkInstance instance, VkPhysicalDevice *physical, uint32_t *count) {
    CHECK(vkEnumeratePhysicalDevices(instance, count, NULL));
    if (*count > MAX_DEVICES) {
        fprintf(stderr, "Vulkan device count exceeds the host limit\n");
        return 0;
    }
    /* Treat VK_INCOMPLETE as a failure, not an inventory of just a prefix. */
    if (*count) CHECK(vkEnumeratePhysicalDevices(instance, count, physical));
    return 1;
cleanup:
    return 0;
}

static uint32_t compute_family(VkPhysicalDevice physical) {
    uint32_t count = 0;
    vkGetPhysicalDeviceQueueFamilyProperties(physical, &count, NULL);
    if (!count || count > MAX_QUEUE_FAMILIES) return UINT32_MAX;
    VkQueueFamilyProperties family[MAX_QUEUE_FAMILIES];
    vkGetPhysicalDeviceQueueFamilyProperties(physical, &count, family);
    for (uint32_t i = 0; i < count; i++) {
        if ((family[i].queueFlags & VK_QUEUE_COMPUTE_BIT) && family[i].queueCount) return i;
    }
    return UINT32_MAX;
}

static int device_uuid(VkInstance instance, VkPhysicalDevice device, uint32_t instance_api, uint32_t device_api,
                       char hex[2 * VK_UUID_SIZE + 1]) {
    if (instance_api < VK_API_VERSION_1_1 || device_api < VK_API_VERSION_1_1) return 0;
    PFN_vkGetPhysicalDeviceProperties2 query = (PFN_vkGetPhysicalDeviceProperties2)
        vkGetInstanceProcAddr(instance, "vkGetPhysicalDeviceProperties2");
    if (!query) return 0;
    VkPhysicalDeviceIDProperties ids = { .sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_ID_PROPERTIES };
    VkPhysicalDeviceProperties2 props = { .sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PROPERTIES_2, .pNext = &ids };
    query(device, &props);
    static const char digits[] = "0123456789abcdef";
    unsigned nonzero = 0;
    for (unsigned i = 0; i < VK_UUID_SIZE; i++) {
        unsigned byte = ids.deviceUUID[i];
        nonzero |= byte;
        hex[2 * i] = digits[byte >> 4];
        hex[2 * i + 1] = digits[byte & 15];
    }
    hex[2 * VK_UUID_SIZE] = '\0';
    return nonzero != 0;
}

static int valid_uuid(const char *text) {
    return strlen(text) == 2 * VK_UUID_SIZE && strspn(text, "0123456789abcdef") == 2 * VK_UUID_SIZE &&
        strspn(text, "0") != 2 * VK_UUID_SIZE;
}

static int list_devices(int include_uuids) {
    VkInstance instance = VK_NULL_HANDLE;
    VkPhysicalDevice physical[MAX_DEVICES];
    uint32_t count = 0, api;
    int properties2_khr, success = 0;
    CHECK(open_instance(&instance, 0, include_uuids, &api, &properties2_khr));
    success = enumerate_devices(instance, physical, &count);
    if (success) {
        printf("FR_VULKAN_INVENTORY %u\n", count);
        for (uint32_t i = 0; i < count; i++) {
            VkPhysicalDeviceProperties p;
            vkGetPhysicalDeviceProperties(physical[i], &p);
            printf("FR_VULKAN_ADAPTER %u %u %u %u %u %u %u\n", i, p.vendorID, p.deviceID,
                   (unsigned)p.deviceType, p.apiVersion, p.driverVersion,
                   (unsigned)(compute_family(physical[i]) != UINT32_MAX));
            fputs("FR_VULKAN_NAME ", stdout);
            print_name(p.deviceName);
            if (include_uuids) {
                char hex[2 * VK_UUID_SIZE + 1];
                printf("FR_VULKAN_UUID %u %s\n", i,
                       device_uuid(instance, physical[i], api, p.apiVersion, hex) ? hex : "unavailable");
            }
        }
    }
cleanup:
    if (instance) vkDestroyInstance(instance, NULL);
    return success && fflush(stdout) == 0 ? 0 : 1;
}

static void print_memory_budget(VkInstance instance, VkPhysicalDevice physical, uint32_t instance_api,
                                uint32_t device_api, int properties2_khr) {
    PFN_vkGetPhysicalDeviceMemoryProperties2 query = NULL;
    if (properties2_khr) {
        query = (PFN_vkGetPhysicalDeviceMemoryProperties2)
            vkGetInstanceProcAddr(instance, "vkGetPhysicalDeviceMemoryProperties2KHR");
    } else if (instance_api >= VK_API_VERSION_1_1 && device_api >= VK_API_VERSION_1_1) {
        query = (PFN_vkGetPhysicalDeviceMemoryProperties2)
            vkGetInstanceProcAddr(instance, "vkGetPhysicalDeviceMemoryProperties2");
    }
    if (!query) { puts("FR_VULKAN_MEMORY unavailable properties2_unavailable"); return; }

    VkExtensionProperties entries[MAX_EXTENSIONS];
    uint32_t count = MAX_EXTENSIONS;
    if (vkEnumerateDeviceExtensionProperties(physical, NULL, &count, entries) != VK_SUCCESS) {
        puts("FR_VULKAN_MEMORY unavailable extension_query_incomplete"); return;
    }
    if (!has_extension(entries, count, VK_EXT_MEMORY_BUDGET_EXTENSION_NAME)) {
        puts("FR_VULKAN_MEMORY unavailable extension_not_advertised"); return;
    }

    VkPhysicalDeviceMemoryBudgetPropertiesEXT budget = {
        .sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_MEMORY_BUDGET_PROPERTIES_EXT };
    VkPhysicalDeviceMemoryProperties2 properties = {
        .sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_MEMORY_PROPERTIES_2, .pNext = &budget };
    query(physical, &properties);
    count = properties.memoryProperties.memoryHeapCount;
    printf("FR_VULKAN_MEMORY available %u\n", count);
    for (uint32_t i = 0; i < count && i < VK_MAX_MEMORY_HEAPS; i++) {
        const VkMemoryHeap *heap = &properties.memoryProperties.memoryHeaps[i];
        printf("FR_VULKAN_HEAP %u %llu %llu %llu %u\n", i, (unsigned long long)heap->size,
               (unsigned long long)budget.heapBudget[i], (unsigned long long)budget.heapUsage[i],
               (unsigned)((heap->flags & VK_MEMORY_HEAP_DEVICE_LOCAL_BIT) != 0));
    }
}

int main(int argc, char **argv) {
    if (argc > 1 && !strcmp(argv[1], "--list-devices")) {
        if (argc == 2) return list_devices(0);
        if (argc == 3 && !strcmp(argv[2], "--include-device-uuids")) return list_devices(1);
        return 2;
    }
    int status = 1;
    VkInstance instance = VK_NULL_HANDLE;
    VkDevice device = VK_NULL_HANDLE;
    VkDescriptorSetLayout layout = VK_NULL_HANDLE;
    VkPipelineLayout pipeline_layout = VK_NULL_HANDLE;
    VkShaderModule shader = VK_NULL_HANDLE;
    VkPipeline pipeline = VK_NULL_HANDLE;
    VkDescriptorPool descriptor_pool = VK_NULL_HANDLE;
    VkCommandPool command_pool = VK_NULL_HANDLE;
    VkFence fence = VK_NULL_HANDLE;
    struct buffer buffers[4] = {0};
    uint32_t buffer_count = 3;
    VkDeviceSize allocated = 0;
    VkPhysicalDevice physical[MAX_DEVICES];
    VkPhysicalDeviceProperties properties;
    uint32_t count = 0, instance_api;
    int properties2_khr, telemetry = 0;
    const char *expected_uuid = NULL;
    char selected_uuid[2 * VK_UUID_SIZE + 1];
    uint32_t spirv[MAX_SHADER / 4];
    FILE *raw = NULL;
    struct fixture_case cases[MAX_CASES];
    if (argc < 5 || argc > 8 || (strcmp(argv[2], "software") && strcmp(argv[2], "hardware"))) {
        fprintf(stderr, "Usage: transition DEVICE_INDEX software|hardware WIDTH HEIGHT [--memory-budget] [--device-uuid HEX]\n");
        return 2;
    }
    for (int i = 5; i < argc; i++) {
        if (!telemetry && !strcmp(argv[i], "--memory-budget")) telemetry = 1;
        else if (!expected_uuid && !strcmp(argv[i], "--device-uuid") && i + 1 < argc && valid_uuid(argv[i + 1]))
            expected_uuid = argv[++i];
        else return 2;
    }
    unsigned long index = bounded_number(argv[1], MAX_DEVICES - 1);
    uint32_t width = (uint32_t)bounded_number(argv[3], 1920), height = (uint32_t)bounded_number(argv[4], 1080);
    if (index >= MAX_DEVICES || !width || width > 1920 || !height || height > 1080) return 2;
    size_t frame_bytes = (size_t)width * height * 4;
    size_t bytes = read_file("transition.spv", spirv, sizeof spirv);
    size_t case_bytes = read_file("cases.bin", cases, sizeof cases);
    size_t case_count = case_bytes / sizeof cases[0];
    if (!bytes || bytes % 4 || spirv[0] != 0x07230203 ||
        case_bytes % sizeof cases[0] || !case_count || case_count > MAX_CASES || case_count * frame_bytes > MAX_OUTPUT) {
        fprintf(stderr, "Invalid bounded transition input\n"); return 2;
    }
    for (size_t n = 0; n < case_count; n++) {
        uint32_t shape = cases[n].shape;
        int matte = shape >= 8;
        int chroma = shape >= 12;
        float max_amount = chroma ? 1.0f : (shape == 6 || shape == 7 ? 4.0f : 0.0f);
        if (!(cases[n].progress >= 0.0f && cases[n].progress <= 1.0f && shape <= 15 &&
              cases[n].zoom_or_tolerance >= 0.0f && cases[n].zoom_or_tolerance <= max_amount &&
              (chroma ? cases[n].key_count >= 1 && cases[n].key_count <= MAX_KEYS : cases[n].key_count == 0) &&
              cases[n].softness >= 0.0f && cases[n].softness <= (chroma ? 1.0f : 0.0f) &&
              cases[n].feather >= 0.0f && cases[n].feather <= 1.0f &&
              cases[n].cx >= (matte ? -0.5f : 0.0f) && cases[n].cx <= (matte ? 1.5f : 1.0f) &&
              cases[n].cy >= (matte ? 0.1f : 0.0f) && cases[n].cy <= (matte ? 8.0f : 1.0f))) return 2;
        if (cases[n].pad[0] || cases[n].pad[1]) return 2;
        for (uint32_t k = 0; k < MAX_KEYS; k++) {
            if (cases[n].keys[k] > (k < cases[n].key_count ? 0xffffffu : 0u)) return 2;
        }
        if (matte) buffer_count = 4;
    }
    CHECK(open_instance(&instance, telemetry, expected_uuid != NULL, &instance_api, &properties2_khr));
    if (!enumerate_devices(instance, physical, &count)) goto cleanup;
    if (index >= count) { fprintf(stderr, "Selected Vulkan device is unavailable\n"); goto cleanup; }
    vkGetPhysicalDeviceProperties(physical[index], &properties);
    uint32_t groups = (width + 63) / 64;
    if (frame_bytes > properties.limits.maxStorageBufferRange ||
        buffer_count > properties.limits.maxPerStageDescriptorStorageBuffers ||
        buffer_count > properties.limits.maxDescriptorSetStorageBuffers ||
        groups > properties.limits.maxComputeWorkGroupCount[0] || height > properties.limits.maxComputeWorkGroupCount[1]) {
        fprintf(stderr, "Selected Vulkan device cannot admit the transition buffers\n"); goto cleanup;
    }
    if ((!strcmp(argv[2], "software") && properties.deviceType != VK_PHYSICAL_DEVICE_TYPE_CPU) ||
        (!strcmp(argv[2], "hardware") && properties.deviceType != VK_PHYSICAL_DEVICE_TYPE_DISCRETE_GPU &&
         properties.deviceType != VK_PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU)) {
        fprintf(stderr, "Selected Vulkan device does not match the requested class\n"); goto cleanup;
    }
    if (expected_uuid) {
        if (!device_uuid(instance, physical[index], instance_api, properties.apiVersion, selected_uuid)) {
            fprintf(stderr, "Selected Vulkan device UUID is unavailable\n"); goto cleanup;
        }
        if (strcmp(expected_uuid, selected_uuid)) {
            fprintf(stderr, "Selected Vulkan device UUID does not match the requested UUID\n"); goto cleanup;
        }
    }
    uint32_t choice = compute_family(physical[index]);
    if (choice == UINT32_MAX) { fprintf(stderr, "No usable Vulkan compute queue family\n"); goto cleanup; }
    float priority = 1;
    VkDeviceQueueCreateInfo queue_info = { .sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO,
        .queueFamilyIndex = choice, .queueCount = 1, .pQueuePriorities = &priority };
    VkDeviceCreateInfo device_info = { .sType = VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO,
        .queueCreateInfoCount = 1, .pQueueCreateInfos = &queue_info };
    CHECK(vkCreateDevice(physical[index], &device_info, NULL, &device));
    VkQueue queue;
    vkGetDeviceQueue(device, choice, 0, &queue);
    VkPhysicalDeviceMemoryProperties memory;
    vkGetPhysicalDeviceMemoryProperties(physical[index], &memory);
    for (uint32_t n = 0; n < buffer_count; n++) CHECK(make_buffer(device, &memory, frame_bytes, &buffers[n], &allocated));
    if (read_file("a.rgba", buffers[0].mapped, frame_bytes) != frame_bytes ||
        read_file("b.rgba", buffers[1].mapped, frame_bytes) != frame_bytes ||
        (buffer_count == 4 && read_file("matte.rgba", buffers[3].mapped, frame_bytes) != frame_bytes)) {
        fprintf(stderr, "Invalid staged Vulkan source size\n"); goto cleanup;
    }

    VkDescriptorSetLayoutBinding bindings[4];
    for (uint32_t n = 0; n < buffer_count; n++) bindings[n] = (VkDescriptorSetLayoutBinding){
        .binding = n, .descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,
        .descriptorCount = 1, .stageFlags = VK_SHADER_STAGE_COMPUTE_BIT };
    VkDescriptorSetLayoutCreateInfo layout_info = { .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO,
        .bindingCount = buffer_count, .pBindings = bindings };
    CHECK(vkCreateDescriptorSetLayout(device, &layout_info, NULL, &layout));
    VkPushConstantRange range = { .stageFlags = VK_SHADER_STAGE_COMPUTE_BIT, .size = sizeof(struct push) };
    VkPipelineLayoutCreateInfo pl_info = { .sType = VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO,
        .setLayoutCount = 1, .pSetLayouts = &layout, .pushConstantRangeCount = 1, .pPushConstantRanges = &range };
    CHECK(vkCreatePipelineLayout(device, &pl_info, NULL, &pipeline_layout));
    VkShaderModuleCreateInfo shader_info = { .sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO,
        .codeSize = bytes, .pCode = spirv };
    CHECK(vkCreateShaderModule(device, &shader_info, NULL, &shader));
    VkComputePipelineCreateInfo compute = { .sType = VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO,
        .stage = { .sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
                   .stage = VK_SHADER_STAGE_COMPUTE_BIT, .module = shader, .pName = "main" },
        .layout = pipeline_layout };
    CHECK(vkCreateComputePipelines(device, VK_NULL_HANDLE, 1, &compute, NULL, &pipeline));

    VkDescriptorPoolSize pool_size = { VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, buffer_count };
    VkDescriptorPoolCreateInfo dp_info = { .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO,
        .maxSets = 1, .poolSizeCount = 1, .pPoolSizes = &pool_size };
    CHECK(vkCreateDescriptorPool(device, &dp_info, NULL, &descriptor_pool));
    VkDescriptorSet set;
    VkDescriptorSetAllocateInfo ds_info = { .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO,
        .descriptorPool = descriptor_pool, .descriptorSetCount = 1, .pSetLayouts = &layout };
    CHECK(vkAllocateDescriptorSets(device, &ds_info, &set));
    VkDescriptorBufferInfo bi[4];
    VkWriteDescriptorSet writes[4];
    for (uint32_t n = 0; n < buffer_count; n++) {
        bi[n] = (VkDescriptorBufferInfo){ .buffer = buffers[n].buffer, .range = frame_bytes };
        writes[n] = (VkWriteDescriptorSet){ .sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET,
            .dstSet = set, .dstBinding = n, .descriptorCount = 1,
            .descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, .pBufferInfo = &bi[n] };
    }
    vkUpdateDescriptorSets(device, buffer_count, writes, 0, NULL);
    VkCommandPoolCreateInfo cp_info = { .sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO, .queueFamilyIndex = choice };
    CHECK(vkCreateCommandPool(device, &cp_info, NULL, &command_pool));
    VkCommandBuffer commands;
    VkCommandBufferAllocateInfo cb_info = { .sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,
        .commandPool = command_pool, .level = VK_COMMAND_BUFFER_LEVEL_PRIMARY, .commandBufferCount = 1 };
    CHECK(vkAllocateCommandBuffers(device, &cb_info, &commands));
    VkFenceCreateInfo fence_info = { .sType = VK_STRUCTURE_TYPE_FENCE_CREATE_INFO };
    CHECK(vkCreateFence(device, &fence_info, NULL, &fence));

    raw = fopen("result.rgba", "wb");
    if (!raw) goto cleanup;
    for (size_t n = 0; n < case_count; n++) {
        CHECK(vkResetCommandPool(device, command_pool, 0));
        CHECK(vkResetFences(device, 1, &fence));
        VkCommandBufferBeginInfo begin = { .sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO,
            .flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT };
        CHECK(vkBeginCommandBuffer(commands, &begin));
        vkCmdBindPipeline(commands, VK_PIPELINE_BIND_POINT_COMPUTE, pipeline);
        vkCmdBindDescriptorSets(commands, VK_PIPELINE_BIND_POINT_COMPUTE, pipeline_layout, 0, 1, &set, 0, NULL);
        struct push parameters = { width, height, cases[n] };
        vkCmdPushConstants(commands, pipeline_layout, VK_SHADER_STAGE_COMPUTE_BIT, 0, sizeof parameters, &parameters);
        vkCmdDispatch(commands, groups, height, 1);
        VkMemoryBarrier barrier = { .sType = VK_STRUCTURE_TYPE_MEMORY_BARRIER,
            .srcAccessMask = VK_ACCESS_SHADER_WRITE_BIT, .dstAccessMask = VK_ACCESS_HOST_READ_BIT };
        vkCmdPipelineBarrier(commands, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, VK_PIPELINE_STAGE_HOST_BIT,
                             0, 1, &barrier, 0, NULL, 0, NULL);
        CHECK(vkEndCommandBuffer(commands));
        VkSubmitInfo submit = { .sType = VK_STRUCTURE_TYPE_SUBMIT_INFO,
            .commandBufferCount = 1, .pCommandBuffers = &commands };
        CHECK(vkQueueSubmit(queue, 1, &submit, fence));
        CHECK(vkWaitForFences(device, 1, &fence, VK_TRUE, UINT64_C(2000000000)));
        if (fwrite(buffers[2].mapped, 1, frame_bytes, raw) != frame_bytes) goto cleanup;
    }
    int closed = fclose(raw);
    raw = NULL;
    if (closed) goto cleanup;
    printf("FR_VULKAN_DEVICE %u %u %u %u %u %llu\n", properties.vendorID, properties.deviceID,
           properties.deviceType, properties.apiVersion, properties.driverVersion, (unsigned long long)allocated);
    print_name(properties.deviceName);
    if (expected_uuid) printf("FR_VULKAN_UUID %lu %s\n", index, selected_uuid);
    if (telemetry) print_memory_budget(instance, physical[index], instance_api, properties.apiVersion, properties2_khr);
    if (fflush(stdout) != 0) goto cleanup;
    status = 0;

cleanup:
    if (raw) fclose(raw);
    if (device) {
        /* The subprocess supervisor also bounds a stuck driver during teardown. */
        vkDeviceWaitIdle(device);
        if (fence) vkDestroyFence(device, fence, NULL);
        if (command_pool) vkDestroyCommandPool(device, command_pool, NULL);
        if (descriptor_pool) vkDestroyDescriptorPool(device, descriptor_pool, NULL);
        if (pipeline) vkDestroyPipeline(device, pipeline, NULL);
        if (shader) vkDestroyShaderModule(device, shader, NULL);
        if (pipeline_layout) vkDestroyPipelineLayout(device, pipeline_layout, NULL);
        if (layout) vkDestroyDescriptorSetLayout(device, layout, NULL);
        for (uint32_t n = 0; n < buffer_count; n++) {
            if (buffers[n].mapped) vkUnmapMemory(device, buffers[n].memory);
            if (buffers[n].buffer) vkDestroyBuffer(device, buffers[n].buffer, NULL);
            if (buffers[n].memory) vkFreeMemory(device, buffers[n].memory, NULL);
        }
        vkDestroyDevice(device, NULL);
    }
    if (instance) vkDestroyInstance(instance, NULL);
    return status;
}