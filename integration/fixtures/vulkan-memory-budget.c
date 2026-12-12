/* Exercise native optional device queries when the CI ICD cannot supply the data. */
#include <assert.h>
#include <string.h>
#include <vulkan/vulkan.h>

static PFN_vkVoidFunction VKAPI_CALL lookup(VkInstance instance, const char *name);
static VkResult VKAPI_CALL extensions(VkPhysicalDevice device, const char *layer, uint32_t *count,
                                     VkExtensionProperties *entries);

#define vkGetInstanceProcAddr lookup
#define vkEnumerateDeviceExtensionProperties extensions
#define main transition_main
#include "../../src/framerudiments/vulkan_assets/transition.c"
#undef main

static const char *expected_name;
static int sampled;
static int zero_uuid;

static void VKAPI_CALL sample(VkPhysicalDevice device, VkPhysicalDeviceMemoryProperties2 *props) {
    assert(device == VK_NULL_HANDLE);
    assert(props->sType == VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_MEMORY_PROPERTIES_2);
    VkPhysicalDeviceMemoryBudgetPropertiesEXT *budget = props->pNext;
    assert(budget->sType == VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_MEMORY_BUDGET_PROPERTIES_EXT);
    assert(!budget->pNext);
    props->memoryProperties.memoryHeapCount = 2;
    props->memoryProperties.memoryHeaps[0] = (VkMemoryHeap){ UINT64_C(8589934592), VK_MEMORY_HEAP_DEVICE_LOCAL_BIT };
    props->memoryProperties.memoryHeaps[1] = (VkMemoryHeap){ UINT64_C(17179869184), 0 };
    budget->heapBudget[0] = UINT64_C(4294967296);
    budget->heapUsage[0] = UINT64_C(6442450944);
    budget->heapBudget[1] = UINT64_C(8589934592);
    sampled++;
}

static void VKAPI_CALL identify(VkPhysicalDevice device, VkPhysicalDeviceProperties2 *props) {
    assert(device == VK_NULL_HANDLE);
    assert(props->sType == VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PROPERTIES_2);
    VkPhysicalDeviceIDProperties *ids = props->pNext;
    assert(ids->sType == VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_ID_PROPERTIES && !ids->pNext);
    if (!zero_uuid) {
        for (unsigned i = 0; i < VK_UUID_SIZE; i++) ids->deviceUUID[i] = (uint8_t)(0xf0 + i);
    }
    sampled++;
}

static PFN_vkVoidFunction VKAPI_CALL lookup(VkInstance instance, const char *name) {
    assert(instance == VK_NULL_HANDLE);
    assert(!strcmp(name, expected_name));
    if (!strcmp(name, "vkGetPhysicalDeviceProperties2")) return (PFN_vkVoidFunction)identify;
    return (PFN_vkVoidFunction)sample;
}

static VkResult VKAPI_CALL extensions(VkPhysicalDevice device, const char *layer, uint32_t *count,
                                     VkExtensionProperties *entries) {
    assert(device == VK_NULL_HANDLE && !layer && *count > 0 && entries);
    *count = 1;
    strcpy(entries[0].extensionName, VK_EXT_MEMORY_BUDGET_EXTENSION_NAME);
    return VK_SUCCESS;
}

int main(int argc, char **argv) {
    if (argc == 2 && !strcmp(argv[1], "uuid")) {
        char hex[2 * VK_UUID_SIZE + 1];
        expected_name = "vkGetPhysicalDeviceProperties2";
        assert(!device_uuid(VK_NULL_HANDLE, VK_NULL_HANDLE, VK_API_VERSION_1_1, VK_API_VERSION_1_0, hex));
        assert(!device_uuid(VK_NULL_HANDLE, VK_NULL_HANDLE, VK_API_VERSION_1_0, VK_API_VERSION_1_1, hex));
        assert(!sampled);
        assert(device_uuid(VK_NULL_HANDLE, VK_NULL_HANDLE, VK_API_VERSION_1_1, VK_API_VERSION_1_1, hex));
        assert(!strcmp(hex, "f0f1f2f3f4f5f6f7f8f9fafbfcfdfeff") && valid_uuid(hex));
        zero_uuid = 1;
        assert(!device_uuid(VK_NULL_HANDLE, VK_NULL_HANDLE, VK_API_VERSION_1_1, VK_API_VERSION_1_1, hex));
        assert(!valid_uuid(hex) && sampled == 2);
        return 0;
    }
    if (argc != 2 || (strcmp(argv[1], "khr") && strcmp(argv[1], "core"))) return 2;
    int khr = !strcmp(argv[1], "khr");
    uint32_t api = khr ? VK_API_VERSION_1_0 : VK_API_VERSION_1_1;
    expected_name = khr ? "vkGetPhysicalDeviceMemoryProperties2KHR" : "vkGetPhysicalDeviceMemoryProperties2";
    print_memory_budget(VK_NULL_HANDLE, VK_NULL_HANDLE, api, api, khr);
    return sampled == 1 && fflush(stdout) == 0 ? 0 : 1;
}