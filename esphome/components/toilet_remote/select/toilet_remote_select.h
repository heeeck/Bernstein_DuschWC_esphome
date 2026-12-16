#pragma once

#include "esphome/components/select/select.h"
#include "esphome/components/toilet_remote/toilet_remote.h"

namespace esphome::toilet_remote {

enum class SelectType : uint8_t { STRENGTH, LIGHT };

/// Strength (options "0".."3" -> `15 0N`) or Light (options "1".."3" -> `5a 0M`).
class ToiletRemoteSelect : public select::Select, public Parented<ToiletRemote> {
 public:
  void set_type(SelectType type) { this->type_ = type; }

 protected:
  void control(size_t index) override {
    if (this->type_ == SelectType::STRENGTH) {
      this->parent_->set_strength(index);
    } else {
      this->parent_->set_light(index + 1);
    }
    this->publish_state(index);
  }

  SelectType type_{SelectType::STRENGTH};
};

}  // namespace esphome::toilet_remote
